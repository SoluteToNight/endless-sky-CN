#!/usr/bin/env python3
"""Endless Sky 简体中文本地化一键发布编排器。

依赖 AgenticRemis 的 `/api/agent/endless-sky/package-release` 导出机制，
为指定上游 Release Tag 或最新 Commit 生成规范化的 6 类标准制品与校验清单：
  1. EndlessSky-<ver>-zh-CN-data.zip                 (独立译文覆盖包)
  2. EndlessSky-<ver>-zh-CN-plugin.zip               (插件化译文包)
  3. EndlessSky-<ver>-zh-CN-win64-clean.zip          (无硬编码注入绿色版)
  4. EndlessSky-<ver>-zh-CN-win64-clean-setup.exe    (无硬编码注入安装程序)
  5. EndlessSky-<ver>-zh-CN-win64-hardcoded.zip      (硬编码注入绿色版)
  6. EndlessSky-<ver>-zh-CN-win64-hardcoded-setup.exe (硬编码注入安装程序)
  + SHA256SUMS.txt / release-manifest.json / RELEASE_NOTES.md

所有构建与硬编码注入均在独立临时 git worktree 中执行，绝不污染主工作树。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from build_android_release import build_android, build_tools, load_baseline, signing_config, verify_baseline_inputs

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_PROJECT_ID = "e7251e11-329f-4c64-9708-2f7b0fb3a0a3"
DEFAULT_REMIS_URL = "http://127.0.0.1:1453"
DEFAULT_GH_REPO = "SoluteToNight/endless-sky-CN"


def log(msg: str) -> None:
    print(f"[release] {msg}", flush=True)


def run_cmd(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    capture: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    log(f"$ {' '.join(str(c) for c in cmd)}")
    return subprocess.run(
        [str(c) for c in cmd],
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=capture,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
    )


def git_rev_parse(repo: Path, ref: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--verify", f"{ref}^{{commit}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise SystemExit(f"无法解析 Git 引用 '{ref}': {proc.stderr.strip()}")
    return proc.stdout.strip()


def read_git_file(commit: str, path: str, repo: Path = REPO_ROOT) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(repo), "show", f"{commit}:{path}"],
        capture_output=True, check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"{commit} 缺少已提交的发布输入 {path}")
    return result.stdout


def prepare_ui_inputs(commit: str, destination: Path, repo: Path = REPO_ROOT) -> None:
    tree = subprocess.check_output(
        ["git", "-C", str(repo), "ls-tree", "-rz", "--name-only", commit, "--", "localization/zh_ui"],
    )
    files = [name for name in tree.decode("utf-8").split("\0") if name.endswith(".txt")]
    if not files:
        raise SystemExit(f"{commit} 缺少已提交的 UI 译文")
    destination.mkdir(parents=True)
    for name in files:
        if Path(name).parent.as_posix() != "localization/zh_ui":
            raise SystemExit(f"UI 译文必须位于 localization/zh_ui 顶层：{name}")
        (destination / Path(name).name).write_bytes(read_git_file(commit, name, repo))


def verify_localization_inputs(commit: str, locked: dict[str, Any], repo: Path = REPO_ROOT) -> None:
    hashes = locked["sha256"]
    ui_names = subprocess.check_output(
        ["git", "-C", str(repo), "ls-tree", "-rz", "--name-only", commit, "--", "localization/zh_ui"],
    ).decode("utf-8").split("\0")
    required = {name for name in ui_names if name.endswith(".txt")}
    required.update(("localization/hardcoded_zh.json", "scripts/inject_hardcoded.py"))
    if set(hashes) != required:
        raise SystemExit("汉化基线的文件清单与实际提交不一致")
    for path, expected in hashes.items():
        if hashlib.sha256(read_git_file(commit, path, repo)).hexdigest() != expected:
            raise SystemExit(f"汉化基线的 SHA-256 与实际提交不一致：{path}")


def http_json(url: str, payload: dict[str, Any] | None = None, timeout: int = 300) -> dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    method = "GET"
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
        method = "POST"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"Remis API 请求失败 ({exc.code}) {url}: {body}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(
            f"无法连接 Remis 后端 ({url}): {exc}\n"
            "请先启动 Remis：uvicorn scripts.web_server:app --host 127.0.0.1 --port 1453"
        ) from exc


def verify_remis_snapshot(manifest: object, upstream_sha: str, requested_id: str | None) -> None:
    if not isinstance(manifest, dict) or manifest.get("commit_sha") != upstream_sha:
        raise SystemExit("Remis 返回的清单无效或上游提交不匹配")
    actual_id = manifest.get("snapshot_id")
    if not isinstance(actual_id, str) or not actual_id.strip():
        raise SystemExit("Remis 未返回有效的快照 ID")
    if requested_id is not None and actual_id != requested_id:
        raise SystemExit("Remis 返回的快照 ID 与请求的 --snapshot-id 不一致")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


_PRECOMPRESSED_EXTS = {
    ".png", ".jpg", ".jpeg", ".avif", ".webp",
    ".ogg", ".mp3", ".flac", ".otf", ".ttf", ".zip", ".gz", ".7z",
}


def zip_directory(src_dir: Path, zip_path: Path, *, prefix: str = "") -> None:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        for file_path in sorted(src_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(src_dir).as_posix()
            arcname = f"{prefix.rstrip('/')}/{rel}" if prefix else rel
            compress_type = (
                zipfile.ZIP_STORED
                if file_path.suffix.lower() in _PRECOMPRESSED_EXTS
                else zipfile.ZIP_DEFLATED
            )
            zf.write(file_path, arcname=arcname, compress_type=compress_type)


def copy_tree_overlay(src_dir: Path, dst_dir: Path, *, exclude_names: set[str] | None = None) -> int:
    count = 0
    excluded = exclude_names or set()
    for src_file in sorted(src_dir.rglob("*")):
        if not src_file.is_file():
            continue
        if src_file.name in excluded:
            continue
        rel = src_file.relative_to(src_dir)
        dst_file = dst_dir / rel
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst_file)
        count += 1
    return count


def extract_game_version_for_plugin(
    upstream_ref: str,
    version_label: str,
    upstream_sha: str | None = None,
) -> str:
    for candidate in (upstream_ref, version_label):
        m = re.search(r"(\d+\.\d+\.\d+)", candidate)
        if m:
            return m.group(1)
    ref = upstream_sha or upstream_ref
    try:
        cmake_text = read_git_file(ref, "CMakeLists.txt").decode("utf-8", errors="replace")
        m = re.search(r'project\("Endless Sky"\s+VERSION\s+(\d+\.\d+\.\d+)', cmake_text)
        if m:
            return m.group(1)
    except SystemExit:
        pass
    return "0.11.4"


def overlay_zh_ui(zh_ui_dir: Path, data_tree: Path) -> list[str]:
    if not zh_ui_dir.is_dir():
        log(f"未找到 zh_ui 目录 ({zh_ui_dir})，跳过 _ui 覆盖")
        return []
    overlaid: list[str] = []
    ui_dst = data_tree / "_ui"
    ui_dst.mkdir(parents=True, exist_ok=True)
    for src in sorted(zh_ui_dir.glob("*.txt")):
        shutil.copy2(src, ui_dst / src.name)
        overlaid.append(f"_ui/{src.name}")
    log(f"已叠加 {len(overlaid)} 个 zh_ui 文件至 data/_ui/")
    return overlaid


def build_plugin_zip(
    data_tree: Path,
    plugin_zip: Path,
    *,
    release_tag: str,
    upstream_ref: str,
    upstream_sha: str | None = None,
    version_label: str,
    copyright_file: Path,
) -> None:
    game_ver = extract_game_version_for_plugin(upstream_ref, version_label, upstream_sha=upstream_sha)
    plugin_txt = (
        'name "Endless Sky 简体中文汉化包 (zh-CN)"\n'
        'about "Endless Sky 简体中文数据译文插件包（由 AgenticRemis 按对应上游版本精确对齐导出）。"\n'
        'about "注意：本插件仅提供数据层中文译文，需配合支持 FreeType CJK 渲染的 Endless Sky 中文版引擎使用。"\n'
        f'version "{release_tag}"\n'
        "authors\n"
        '\t"园丁号（SoluteToNight）"\n'
        "tags\n"
        '\t"localization"\n'
        '\t"zh-CN"\n'
        '\t"translation"\n'
        "dependencies\n"
        f'\t"game version" "{game_ver}"\n'
    )
    readme_md = (
        f"# Endless Sky 简体中文汉化插件包 ({release_tag})\n\n"
        f"- 对应上游版本：`{upstream_ref}`\n"
        f"- 发布标签：`{release_tag}`\n\n"
        "## 安装方法\n\n"
        "1. 确保您使用的是支持 FreeType 中文字体渲染的 `endless-sky-CN` 引擎。\n"
        "2. Endless Sky 0.10.13 及以上版本可直接将本 `.zip` 放入 `plugins/` 目录，或解压出 `endless-sky-zh-CN/` 文件夹放入 `plugins/` 目录：\n"
        "   - Windows：`%APPDATA%\\endless-sky\\plugins\\` 或游戏根目录 `plugins\\`\n"
        "   - Linux：`~/.local/share/endless-sky/plugins/`\n"
        "   - macOS：`~/Library/Application Support/endless-sky/plugins/`\n"
        "3. 启动游戏后在「插件 / Plugins」菜单中确认启用。\n\n"
        "## 注意事项\n\n"
        "受 Endless Sky 插件加载机制限制，部分数据节点在插件模式下表现为追加而非完全覆盖。"
        "如遇个别条目双语并存，建议改用 `*-zh-CN-data.zip` 覆盖包或完整中文安装包。\n"
    )

    plugin_zip.parent.mkdir(parents=True, exist_ok=True)
    root_folder = "endless-sky-zh-CN"
    with zipfile.ZipFile(plugin_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        # Endless Sky's ZipFile::Exists() checks unzLocateFile(..., "dir/") for plugin detection,
        # so explicit directory entries are required for unextracted .zip plugin loading.
        written_dirs: set[str] = set()

        def ensure_dir(dir_arcname: str) -> None:
            arc = dir_arcname.rstrip("/") + "/"
            if arc not in written_dirs:
                zf.writestr(zipfile.ZipInfo(arc), b"")
                written_dirs.add(arc)

        ensure_dir(root_folder)
        ensure_dir(f"{root_folder}/data")
        zf.writestr(f"{root_folder}/plugin.txt", plugin_txt.encode("utf-8"))
        zf.writestr(f"{root_folder}/README.md", readme_md.encode("utf-8"))
        if copyright_file.is_file():
            zf.write(copyright_file, arcname=f"{root_folder}/copyright")
        for file_path in sorted(data_tree.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(data_tree).as_posix()
            if rel == "release_package_manifest.json":
                zf.write(file_path, arcname=f"{root_folder}/{rel}")
            else:
                parts = rel.split("/")[:-1]
                cur = f"{root_folder}/data"
                for part in parts:
                    cur = f"{cur}/{part}"
                    ensure_dir(cur)
                zf.write(file_path, arcname=f"{root_folder}/data/{rel}")


def build_data_zip(data_tree: Path, data_zip: Path) -> None:
    data_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(data_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(data_tree.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(data_tree).as_posix()
            if rel == "release_package_manifest.json":
                zf.write(file_path, arcname=rel)
            else:
                zf.write(file_path, arcname=f"data/{rel}")


def run_cpack_installer(
    build_dir: Path,
    out_dir: Path,
    package_stem: str,
    env: dict[str, str],
) -> Path:
    run_cmd(
        [
            "cpack",
            "-C",
            "Release",
            "-G",
            "NSIS",
            "--config",
            str(build_dir / "CPackConfig.cmake"),
            "-B",
            str(out_dir),
            "-D",
            f"CPACK_PACKAGE_FILE_NAME={package_stem}",
        ],
        cwd=build_dir,
        env=env,
    )
    expected = out_dir / f"{package_stem}.exe"
    if not expected.is_file():
        raise SystemExit(f"CPack 未产出预期的安装程序: {expected}")
    cpack_tmp = out_dir / "_CPack_Packages"
    if cpack_tmp.exists():
        shutil.rmtree(cpack_tmp, ignore_errors=True)
    return expected


def render_release_notes(manifest: dict[str, Any]) -> str:
    remis = manifest["remis_export"]
    hc = manifest.get("hardcoded_injection") or {}
    lines = [
        f"# Endless Sky 简体中文版 `{manifest['release_tag']}`",
        "",
        "- **汉化作者**：园丁号（SoluteToNight）",
        "- **开源地址**：https://github.com/SoluteToNight/endless-sky-CN",
        "- **QQ交流群**：619684526（免费开源严禁倒卖，欢迎加群反馈）",
        f"- **上游基准**：`{manifest['upstream_ref']}` (`{manifest['upstream_sha'][:9]}`)",
        f"- **汉化源码**：`{manifest['build_ref']}` (`{manifest['build_sha'][:9]}`)",
        f"- **构建时间 (UTC)**：`{manifest['built_at_utc']}`",
        f"- **数据译文覆盖率（AgenticRemis）**：`{remis['translated_entries']} / {remis['total_entries']}` (**{remis['coverage_pct']}%**，"
        f"current_exact={remis['tier_counts']['current_exact']}, "
        f"archive_exact={remis['tier_counts']['archive_exact']}, "
        f"unique_source={remis['tier_counts']['unique_source']}, "
        f"fallback_english={remis['tier_counts']['fallback_english']})",
    ]
    if hc:
        lines.append(
            f"- **硬编码注入命中率**：`{hc.get('matched_entries', 0)} / {hc.get('total_entries', 0)}` "
            f"(**{hc.get('match_rate_pct', 0)}%**)"
        )
    if android := manifest.get("android"):
        lines.append(
            f"- **Android 基准**：endless-mobile `{android['mobile_tag']}` "
            f"(`{android['mobile_sha'][:9]}`)，中文源码 `{android['source_commit'][:9]}`"
        )
    lines.extend([
        f"- **UI 译文覆盖 (`localization/zh_ui`)**：{len(manifest.get('zh_ui_overlaid', []))} 个文件",
        "",
        "## 制品说明",
        "",
        "| 文件名 | 大小 | 说明 |",
        "|---|---:|---|",
    ])
    for art in manifest["artifacts"]:
        size_mb = art["size_bytes"] / (1024 * 1024)
        lines.append(f"| `{art['name']}` | {size_mb:.2f} MB | {art['description']} |")
    lines.extend(["", "## 版本选择建议", ""])
    if any("-win64-" in art["name"] for art in manifest["artifacts"]):
        lines.extend([
            "- **Windows 完整汉化**：下载 `*-win64-hardcoded.zip`，或在有安装程序时下载 `*-win64-hardcoded-setup.exe`。",
            "- **Windows 无硬编码注入版**：下载 `*-win64-clean.zip`，或在有安装程序时下载 `*-win64-clean-setup.exe`。",
        ])
    if android := manifest.get("android"):
        lines.append(
            "- **Android**：下载 `*-android.apk` 安装，支持 ARM 64 位和 32 位。"
            if android["signed"] else
            "- **Android**：`*-android-unsigned.apk` 需签名后才能安装。"
        )
    lines.extend([
        "- **仅更新译文（CJK 构建）**：`*-zh-CN-data.zip` 仅限同一上游基线且匹配的 CJK 构建。"
        "请核对包内 `release_package_manifest.json` 的 `commit_sha` 与已安装版本对应的 "
        "`release-manifest.json` 的 `upstream_sha`，完整 SHA 必须一致。"
        "若不同或无法确认，请在新目录安装完整版，不要覆盖旧目录。",
    ])
    if any("-winmm-Chinese.zip" in art["name"] for art in manifest["artifacts"]):
        lines.append(
            "- **原版 / Steam + `winmm.dll` 插件文本包（插件作者：农科院葡萄猪）**：下载 `*-zh-CN-winmm-Chinese.zip`，"
            "将其重命名为 `Chinese.zip` 后与 `winmm.dll`、`font.ttf` 一同放入原版游戏目录即可使用最新 Remis 译文。"
        )
    lines.append("")
    return "\n".join(lines)


def publish_github_release(
    gh_repo: str,
    release_tag: str,
    build_sha: str,
    notes_file: Path,
    upload_files: list[Path],
    *,
    prerelease: bool,
    draft: bool,
) -> None:
    rolling = release_tag == "continuous-cn"
    view = subprocess.run(
        ["gh", "release", "view", release_tag, "-R", gh_repo],
        capture_output=True,
        text=True,
        check=False,
    )
    if view.returncode == 0 and not rolling:
        raise SystemExit(f"{release_tag} 已存在。修订译文或源码时请使用新的发布版本号。")
    if rolling:
        run_cmd(["git", "-C", str(REPO_ROOT), "tag", "--force", release_tag, build_sha])
        run_cmd(["git", "-C", str(REPO_ROOT), "push", "origin", "--force", f"refs/tags/{release_tag}"])
    else:
        existing_tag = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--verify", f"refs/tags/{release_tag}^{{commit}}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if existing_tag.returncode != 0:
            run_cmd(["git", "-C", str(REPO_ROOT), "tag", "-a", release_tag, build_sha, "-m", f"Release {release_tag}"])
        elif existing_tag.stdout.strip() != build_sha:
            raise SystemExit(f"现有 Git tag {release_tag} 指向不同的汉化提交")
        run_cmd(["git", "-C", str(REPO_ROOT), "push", "origin", f"refs/tags/{release_tag}"])

    if view.returncode == 0:
        edit_cmd = [
            "gh", "release", "edit", release_tag,
            "-R", gh_repo,
            "--title", f"Endless Sky 简体中文版 {release_tag}",
            "--notes-file", str(notes_file),
        ]
        if prerelease:
            edit_cmd.append("--prerelease")
        run_cmd(edit_cmd)
        run_cmd(["gh", "release", "upload", release_tag, "-R", gh_repo, "--clobber", *[str(p) for p in upload_files]])
    else:
        create_cmd = [
            "gh", "release", "create", release_tag,
            "-R", gh_repo,
            "--title", f"Endless Sky 简体中文版 {release_tag}",
            "--notes-file", str(notes_file),
        ]
        if prerelease:
            create_cmd.append("--prerelease")
        if draft:
            create_cmd.append("--draft")
        create_cmd.extend(str(p) for p in upload_files)
        run_cmd(create_cmd)


def main() -> None:
    parser = argparse.ArgumentParser(description="Endless Sky 简体中文版一键发布流水线")
    parser.add_argument("--build-ref", help="桌面构建使用的 Git 分支、Tag 或提交，独立 Android 构建可省略")
    parser.add_argument("--upstream-ref", help="Remis 源数据的上游 Git Tag 或提交，独立 Android 构建默认读取基线")
    parser.add_argument("--release-tag", required=True, help="发布 Tag 名称（如 v0.11.4-cn 或 continuous-cn）")
    parser.add_argument("--version-label", required=True, help="制品文件名版本标识（如 v0.11.4 或 continuous）")
    parser.add_argument("--remis-url", default=DEFAULT_REMIS_URL, help=f"Remis 后端地址（默认 {DEFAULT_REMIS_URL}）")
    parser.add_argument("--project-id", default=DEFAULT_PROJECT_ID, help=f"Remis 项目 ID（默认 {DEFAULT_PROJECT_ID}）")
    parser.add_argument("--snapshot-id", help="复建时使用的 Remis 译文与原文快照 ID")
    parser.add_argument("--output-root", default=str(REPO_ROOT / "releases"), help="发布产物根目录（默认 releases/）")
    parser.add_argument("--mapping", help="可选：显式指定 hardcoded_zh.json 路径")
    parser.add_argument("--zh-ui-dir", help="可选：显式指定 zh_ui 目录路径")
    parser.add_argument("--strict-hardcoded", action="store_true", help="硬编码注入存在未命中条目时中止构建")
    parser.add_argument("--skip-build", action="store_true", help="跳过 Windows 构建，可单独构建 Android")
    parser.add_argument("--skip-winmm-zip", action="store_true", help="跳过生成原版 + winmm.dll (v7.3.x) 兼容词库包 Chinese.zip")
    parser.add_argument("--include-plugin", action="store_true", help="实验性：额外生成插件化译文包（默认关闭，因 ES 插件合并机制会产生重复任务警告与双语追加）")
    parser.add_argument("--skip-installer", action="store_true", help="跳过 NSIS 安装程序生成")
    parser.add_argument("--android-repo", type=Path, help="包含 Android 汉化提交的 endless-mobile Git 仓库")
    parser.add_argument("--android-commit", help="构建 Android APK 的完整 Git SHA，仅限版本 tag")
    parser.add_argument("--keep-worktree", action="store_true", help="构建完成后保留临时 worktree 便于调试")
    parser.add_argument("--publish", action="store_true", help="完成后通过 gh release 自动发布到 GitHub")
    parser.add_argument("--prerelease", action="store_true", help="标记为 GitHub Pre-release（用于 continuous-cn）")
    parser.add_argument("--draft", action="store_true", help="以 Draft 草稿模式创建 GitHub Release")
    parser.add_argument("--gh-repo", default=DEFAULT_GH_REPO, help=f"GitHub 目标仓库（默认 {DEFAULT_GH_REPO}）")
    args = parser.parse_args()

    stable_tag = re.fullmatch(r"(v\d+\.\d+\.\d+)-cn(?:\.(\d+))?", args.release_tag)
    if args.release_tag == "continuous-cn":
        version_label = "continuous"
        args.prerelease = True
    elif stable_tag:
        game_version, revision = stable_tag.groups()
        version_label = f"{game_version}-r{revision}" if revision else game_version
    else:
        parser.error("发布 tag 必须是 vX.Y.Z-cn、vX.Y.Z-cn.<rev> 或 continuous-cn")
    if args.version_label != version_label:
        parser.error(f"制品版本标识必须是 {version_label}")
    if bool(args.android_repo) != bool(args.android_commit):
        parser.error("--android-repo 与 --android-commit 必须一起提供")
    if args.android_commit and (not stable_tag or args.mapping or args.zh_ui_dir):
        parser.error("Android 制品仅随版本 tag 构建，并使用该 tag 锁定的汉化输入")

    required_base = stable_tag.group(1) if stable_tag else "continuous"
    android_baseline = None
    if args.android_commit:
        args.android_repo = args.android_repo.resolve()
        android_baseline = load_baseline(args.android_repo, args.android_commit)

    android_only = args.skip_build and not args.build_ref and android_baseline is not None
    input_repo = REPO_ROOT
    if android_only:
        if android_baseline.get("schema_version", 1) != 2:
            parser.error("旧 Android 基线需指定 --build-ref 和 --upstream-ref")
        if args.publish or args.include_plugin:
            parser.error("独立 Android 构建输出本机制品；自动上传和插件打包使用桌面版本发布入口")
        input_repo = args.android_repo
        build_sha = args.android_commit
        upstream_sha = android_baseline["upstream_sha"]
        if args.upstream_ref and args.upstream_ref not in (android_baseline["upstream_ref"], upstream_sha):
            parser.error("--upstream-ref 与 Android 基线锁定的游戏上游不同")
        args.upstream_ref = android_baseline["upstream_ref"]
        args.build_ref = build_sha
    else:
        if not args.build_ref or not args.upstream_ref:
            parser.error("桌面发布必须同时指定 --build-ref 和 --upstream-ref")
        build_sha = git_rev_parse(REPO_ROOT, args.build_ref)
        upstream_sha = git_rev_parse(REPO_ROOT, args.upstream_ref)

    locked = json.loads(read_git_file(build_sha, "localization/baseline.json", input_repo))
    if locked["upstream_ref"] != required_base:
        raise SystemExit(f"发布名要求基线 {required_base}，汉化提交基线为 {locked['upstream_ref']}")
    if locked["upstream_commit"] != upstream_sha:
        raise SystemExit(f"汉化基线要求上游 {locked['upstream_commit']}，实际指定了 {upstream_sha}")
    verify_localization_inputs(build_sha, locked, input_repo)
    if android_baseline is not None:
        args.snapshot_id = verify_baseline_inputs(
            args.android_repo, args.android_commit, android_baseline, required_base, upstream_sha,
            None if android_only else build_sha, args.snapshot_id,
        )
        if not android_only and android_baseline.get("schema_version") == 2:
            mobile_inputs = json.loads(read_git_file(
                args.android_commit, "localization/baseline.json", args.android_repo,
            ))
            verify_localization_inputs(args.android_commit, mobile_inputs, args.android_repo)
            desktop_ui = {name: digest for name, digest in locked["sha256"].items()
                          if name.startswith("localization/zh_ui/")}
            mobile_ui = {name: digest for name, digest in mobile_inputs["sha256"].items()
                         if name.startswith("localization/zh_ui/")}
            if desktop_ui != mobile_ui:
                raise SystemExit("配套发行要求两端共用 UI 覆盖；Android 可使用独立构建入口")
        android_signing = signing_config(args.publish)
        android_tools = build_tools()
    if args.publish and (args.mapping or args.zh_ui_dir):
        raise SystemExit("正式发布只允许使用汉化提交内锁定的 UI 和注入映射")
    injector = read_git_file(build_sha, "scripts/inject_hardcoded.py", input_repo)
    mapping = Path(args.mapping).read_bytes() if args.mapping else read_git_file(
        build_sha, "localization/hardcoded_zh.json", input_repo
    )
    log(f"Build Ref: {args.build_ref} -> {build_sha[:12]}")
    log(f"Upstream Ref: {args.upstream_ref} -> {upstream_sha[:12]}")

    # 1. Preflight Remis
    preflight = http_json(f"{args.remis_url.rstrip('/')}/api/agent/preflight")
    if preflight.get("status") != "ready":
        raise SystemExit(f"Remis 预检未就绪: {preflight}")
    log(f"Remis 预检通过 (v{preflight.get('release_check', {}).get('current_version', '?')})")

    out_dir = Path(args.output_root).resolve() / args.release_tag
    out_dir.mkdir(parents=True)
    export_dir = out_dir / "inputs" / "remis"

    # 2. Export translation tree via Remis package-release
    log(f"调用 Remis 导出 {args.upstream_ref} 对齐译文...")
    remis_manifest = http_json(
        f"{args.remis_url.rstrip('/')}/api/agent/endless-sky/package-release",
        payload={
            "project_id": args.project_id,
            "git_repo_path": str(input_repo),
            "release_tag": upstream_sha,
            "expected_commit_sha": upstream_sha,
            "output_dir": str(export_dir),
            "language": "zh-CN",
            "create_zip": True,
            "create_source_zip": True,
            "snapshot_id": args.snapshot_id,
            "approved": True,
        },
        timeout=600,
    )
    verify_remis_snapshot(remis_manifest, upstream_sha, args.snapshot_id)
    log(
        f"Remis 导出完成: {remis_manifest['files_packaged']} 文件, "
        f"覆盖率 {remis_manifest['coverage_pct']}% "
        f"({remis_manifest['translated_entries']}/{remis_manifest['total_entries']})"
    )

    # 3. Prepare isolated worktree (if building) or read zh_ui directly
    worktree_dir: Path | None = None
    worktree_created = False
    hardcoded_report: dict[str, Any] | None = None
    android_meta: dict[str, Any] | None = None
    winmm_meta: dict[str, Any] | None = None
    artifacts_meta: list[dict[str, Any]] = []
    zh_ui_overlaid: list[str] = []

    def register_artifact(path: Path, description: str) -> None:
        artifacts_meta.append({
            "name": path.name,
            "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "description": description,
        })

    try:
        if not args.skip_build:
            worktree_root = REPO_ROOT / ".release-worktrees"
            worktree_root.mkdir(parents=True, exist_ok=True)
            safe_wt_name = re.sub(r"[^A-Za-z0-9._-]+", "_", args.release_tag)
            checkout_parent = Path(tempfile.mkdtemp(prefix=f"es-release-{safe_wt_name}-", dir=worktree_root))
            worktree_dir = checkout_parent / REPO_ROOT.name
            run_cmd(["git", "-C", str(REPO_ROOT), "worktree", "add", "--detach", str(worktree_dir), build_sha])
            worktree_created = True

        # Resolve zh_ui source directory (prefer worktree's localization/zh_ui if present)
        if args.zh_ui_dir:
            zh_ui_src = Path(args.zh_ui_dir).resolve()
        else:
            zh_ui_src = out_dir / "inputs" / "zh_ui"
            prepare_ui_inputs(build_sha, zh_ui_src, input_repo)
        if not zh_ui_src.is_dir():
            raise SystemExit(f"UI 译文目录不存在：{zh_ui_src}")
        ui_hashes = {p.name: sha256_file(p) for p in sorted(zh_ui_src.glob("*.txt"))}
        zh_ui_overlaid = overlay_zh_ui(zh_ui_src, export_dir)
        export_manifest = {key: value for key, value in remis_manifest.items()
                           if key not in {"output_dir", "zip_path", "source_zip_path"}}
        (export_dir / "release_package_manifest.json").write_text(
            json.dumps(export_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        # 4. Package data zip (and winmm.dll compatible Chinese.zip / optional experimental plugin zip)
        ver = args.version_label
        data_zip = out_dir / f"EndlessSky-{ver}-zh-CN-data.zip"
        build_data_zip(export_dir, data_zip)
        register_artifact(data_zip, "独立译文覆盖包（含主数据与 _ui，仅限同一上游基线且匹配的 CJK 构建；不确定时请在新目录安装完整版）")

        if not args.skip_winmm_zip:
            scripts_dir = str(Path(__file__).resolve().parent)
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            from build_winmm_chinese_zip import build_winmm_chinese_zip

            winmm_zip = out_dir / f"EndlessSky-{ver}-zh-CN-winmm-Chinese.zip"
            hc_mapping_path = out_dir / "inputs" / "hardcoded_zh.json"
            winmm_meta = build_winmm_chinese_zip(
                source_zip=Path(remis_manifest["source_zip_path"]),
                export_dir=export_dir,
                output_zip=winmm_zip,
                compat_dir=REPO_ROOT / "localization" / "winmm_compat",
                hardcoded_json=hc_mapping_path if hc_mapping_path.is_file() else None,
            )
            log(
                f"winmm 兼容词库包生成完成: {winmm_zip.name} "
                f"(global={winmm_meta['global_entries']}, templates={winmm_meta['template_entries']}, "
                f"planets={winmm_meta['entities']['planets']}, systems={winmm_meta['entities']['systems']})"
            )
            register_artifact(
                winmm_zip,
                "原版 Endless Sky + winmm.dll (v7.3.x) 兼容词库包（改名为 Chinese.zip 放入原版目录即可）",
            )

        if args.include_plugin:
            plugin_zip = out_dir / f"EndlessSky-{ver}-zh-CN-plugin.zip"
            copyright_src = out_dir / "inputs" / "copyright"
            copyright_src.write_bytes(read_git_file(build_sha, "copyright"))
            build_plugin_zip(
                export_dir,
                plugin_zip,
                release_tag=args.release_tag,
                upstream_ref=args.upstream_ref,
                upstream_sha=upstream_sha,
                version_label=ver,
                copyright_file=copyright_src,
            )
            register_artifact(plugin_zip, "实验性：Endless Sky 插件化译文包（不推荐直接替代覆盖包）")

        if android_baseline:
            apk, source, android_meta = build_android(
                args.android_repo, args.android_commit, android_baseline, export_dir, out_dir, ver,
                android_signing, android_tools,
            )
            signing_label = "已签名" if android_meta["signed"] else "未签名"
            register_artifact(apk, f"Android 中文版 APK（{signing_label}，ARM 64 位和 32 位）")
            register_artifact(source, "Android 版对应源码补丁及复建说明")

        # 5. Build clean & hardcoded variants inside isolated worktree
        if not args.skip_build:
            # Overlay translated data/ into temporary worktree so BOTH cmake --install and cpack include Chinese data
            overlaid_count = copy_tree_overlay(
                export_dir,
                worktree_dir / "data",
                exclude_names={"release_package_manifest.json"},
            )
            log(f"已向临时 worktree/data/ 叠加 {overlaid_count} 个译文文件")

            build_env = os.environ.copy()
            vcpkg_root = REPO_ROOT / "vcpkg"
            vcpkg_toolchain = vcpkg_root / "scripts" / "buildsystems" / "vcpkg.cmake"
            vcpkg_installed = REPO_ROOT / "build" / "mingw" / "vcpkg_installed"

            cmake_configure = [
                "cmake",
                "--preset",
                "mingw",
                "-DBUILD_TESTING=OFF",
            ]
            if vcpkg_toolchain.is_file():
                cmake_configure.append(f"-DCMAKE_TOOLCHAIN_FILE={vcpkg_toolchain.as_posix()}")
            if vcpkg_installed.is_dir():
                cmake_configure.append(f"-DVCPKG_INSTALLED_DIR={vcpkg_installed.as_posix()}")
                cmake_configure.append("-DVCPKG_MANIFEST_INSTALL=OFF")

            run_cmd(cmake_configure, cwd=worktree_dir, env=build_env)
            wt_build_dir = worktree_dir / "build" / "mingw"

            # --- Clean variant ---
            log("=== 构建 Clean 变体（无硬编码注入） ===")
            run_cmd(["cmake", "--build", str(wt_build_dir), "--config", "Release"], cwd=worktree_dir, env=build_env)
            clean_install = worktree_dir / "install" / "clean"
            run_cmd(
                ["cmake", "--install", str(wt_build_dir), "--config", "Release", "--prefix", str(clean_install)],
                cwd=worktree_dir,
                env=build_env,
            )
            clean_zip = out_dir / f"EndlessSky-{ver}-zh-CN-win64-clean.zip"
            zip_directory(clean_install, clean_zip)
            register_artifact(clean_zip, "Windows x64 无硬编码注入版绿色便携包")

            if not args.skip_installer:
                clean_setup = run_cpack_installer(
                    wt_build_dir,
                    out_dir,
                    f"EndlessSky-{ver}-zh-CN-win64-clean-setup",
                    build_env,
                )
                register_artifact(clean_setup, "Windows x64 无硬编码注入版 NSIS 安装程序")

            # --- Hardcoded variant ---
            log("=== 构建 Hardcoded 变体（硬编码注入） ===")
            wt_inject_script = worktree_dir / "scripts" / "inject_hardcoded.py"
            mapping_path = out_dir / "inputs" / "hardcoded_zh.json"
            mapping_path.write_bytes(mapping)

            hc_report_path = out_dir / "_hardcoded_report.json"
            inject_cmd = [
                sys.executable,
                str(wt_inject_script),
                "--mapping",
                str(mapping_path),
                "--report-json",
                str(hc_report_path),
            ]
            if args.strict_hardcoded or args.publish or not args.mapping:
                inject_cmd.append("--strict")

            try:
                run_cmd(inject_cmd, cwd=worktree_dir, env=build_env)
                if hc_report_path.is_file():
                    hardcoded_report = json.loads(hc_report_path.read_text(encoding="utf-8"))
                run_cmd(["cmake", "--build", str(wt_build_dir), "--config", "Release"], cwd=worktree_dir, env=build_env)
                hc_install = worktree_dir / "install" / "hardcoded"
                run_cmd(
                    ["cmake", "--install", str(wt_build_dir), "--config", "Release", "--prefix", str(hc_install)],
                    cwd=worktree_dir,
                    env=build_env,
                )
                hc_zip = out_dir / f"EndlessSky-{ver}-zh-CN-win64-hardcoded.zip"
                zip_directory(hc_install, hc_zip)
                register_artifact(hc_zip, "Windows x64 硬编码注入版绿色便携包")

                if not args.skip_installer:
                    hc_setup = run_cpack_installer(
                        wt_build_dir,
                        out_dir,
                        f"EndlessSky-{ver}-zh-CN-win64-hardcoded-setup",
                        build_env,
                    )
                    register_artifact(hc_setup, "Windows x64 硬编码注入版 NSIS 安装程序")
            finally:
                if (wt_inject_script.parent / ".injected_state.json").exists():
                    run_cmd([sys.executable, str(wt_inject_script), "--restore"], cwd=worktree_dir, env=build_env)
                hc_report_path.unlink(missing_ok=True)
    finally:
        if worktree_created and worktree_dir is not None and not args.keep_worktree:
            log(f"清理临时 worktree: {worktree_dir}")
            run_cmd(["git", "-C", str(REPO_ROOT), "worktree", "remove", "--force", str(worktree_dir)])
            worktree_dir.parent.rmdir()
        if export_dir.exists():
            shutil.rmtree(export_dir, ignore_errors=True)

    # 6. Write SHA256SUMS.txt, release-manifest.json, RELEASE_NOTES.md
    sha_lines = [f"{a['sha256']}  {a['name']}" for a in artifacts_meta]
    sha_file = out_dir / "SHA256SUMS.txt"
    sha_file.write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

    manifest = {
        "schema_version": 1,
        "release_tag": args.release_tag,
        "version_label": args.version_label,
        "build_ref": args.build_ref,
        "build_sha": build_sha,
        "upstream_ref": args.upstream_ref,
        "upstream_sha": upstream_sha,
        "built_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "remis_export": {
            "project_id": args.project_id,
            "snapshot_id": remis_manifest["snapshot_id"],
            "source_snapshot_id": remis_manifest["source_snapshot_id"],
            "translation_snapshot_id": remis_manifest["translation_snapshot_id"],
            "source_zip_sha256": sha256_file(Path(remis_manifest["source_zip_path"])),
            "translation_zip_sha256": sha256_file(Path(remis_manifest["zip_path"])),
            "files_packaged": remis_manifest["files_packaged"],
            "total_entries": remis_manifest["total_entries"],
            "translated_entries": remis_manifest["translated_entries"],
            "fallback_english_entries": remis_manifest["fallback_english_entries"],
            "coverage_pct": remis_manifest["coverage_pct"],
            "tier_counts": remis_manifest["tier_counts"],
        },
        "zh_ui_overlaid": zh_ui_overlaid,
        "localization_input_sha256": {
            "zh_ui": ui_hashes,
            "hardcoded_mapping": hashlib.sha256(mapping).hexdigest(),
            "injector": hashlib.sha256(injector).hexdigest(),
        },
        "hardcoded_injection": (
            {
                "total_entries": hardcoded_report["total_entries"],
                "matched_entries": hardcoded_report["matched_entries"],
                "failed_entries": hardcoded_report["failed_entries"],
                "match_rate_pct": hardcoded_report["match_rate_pct"],
                "modified_file_count": len(hardcoded_report.get("modified_files", [])),
            }
            if hardcoded_report
            else None
        ),
        "artifacts": artifacts_meta,
    }
    manifest_file = out_dir / "release-manifest.json"
    if android_meta:
        manifest["android"] = android_meta
    if winmm_meta:
        manifest["winmm_chinese_zip"] = winmm_meta
    manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    notes_file = out_dir / "RELEASE_NOTES.md"
    notes_file.write_text(render_release_notes(manifest), encoding="utf-8")

    log(f"发布产物已生成至: {out_dir}")
    for a in artifacts_meta:
        log(f"  - {a['name']} ({a['size_bytes'] / (1024 * 1024):.2f} MB)")

    if args.publish:
        upload_files = [out_dir / a["name"] for a in artifacts_meta] + [sha_file, manifest_file]
        publish_github_release(
            args.gh_repo,
            args.release_tag,
            build_sha,
            notes_file,
            upload_files,
            prerelease=args.prerelease,
            draft=args.draft,
        )
        log(f"已发布至 GitHub Release: https://github.com/{args.gh_repo}/releases/tag/{args.release_tag}")


if __name__ == "__main__":
    main()
