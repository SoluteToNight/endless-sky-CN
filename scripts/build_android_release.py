"""Build the mobile port from its locked source and translation inputs."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


PACKAGE = "com.github.thewierdnut.endless_mobile.zh"
MOBILE_REPO_URL = "https://github.com/thewierdnut/endless-mobile"
ABIS = ("arm64-v8a", "armeabi-v7a")
SIGNING_VARS = ("ES_ANDROID_KEYSTORE", "ES_ANDROID_KEY_ALIAS", "ES_ANDROID_STORE_PASS", "ES_ANDROID_KEY_PASS")
CORE_PATHS = (
    "source/text/Utf8.cpp", "source/text/Utf8.h",
    "source/text/TextureAtlas.cpp", "source/text/TextureAtlas.h",
    "source/text/GlyphCache.h", "source/text/DisplayLabel.h",
    "shaders/font.vert", "data/Ubuntu-Regular.ttf", "data/SourceHanSansCN-Regular.otf",
)


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def load_baseline(repo: Path, commit: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise SystemExit("--android-commit 必须是 Android 汉化源码的完整 Git SHA")
    baseline = json.loads(git(repo, "show", f"{commit}:android/app/release-baseline.json"))
    schema = baseline.get("schema_version", 1)
    if schema not in (1, 2):
        raise SystemExit("不支持此 Android 发布基线格式")
    fields = ("mobile_sha", "desktop_sha") if schema == 1 else ("mobile_sha", "core_sha")
    for field in (*fields, "upstream_sha"):
        if not re.fullmatch(r"[0-9a-f]{40}", baseline.get(field, "")):
            raise SystemExit(f"Android 发布基线的 {field} 必须是完整 Git SHA")
    if schema == 2 and not re.fullmatch(r"[0-9a-f]{64}", baseline.get("remis_snapshot_id", "")):
        raise SystemExit("Android 发布基线必须锁定完整的 Remis 快照 ID")
    for field in fields:
        if subprocess.run(
            ["git", "-C", str(repo), "merge-base", "--is-ancestor", baseline[field], commit], check=False
        ).returncode:
            raise SystemExit(f"Android 提交没有包含基线锁定的 {field}")
    return baseline


def verify_baseline_inputs(
    repo: Path, commit: str, baseline: dict, upstream_ref: str, upstream_sha: str,
    desktop_sha: str | None, snapshot_id: str | None,
) -> str | None:
    if baseline.get("schema_version", 1) == 2:
        if (baseline["upstream_ref"], baseline["upstream_sha"]) != (upstream_ref, upstream_sha):
            raise SystemExit("Android 发布锁定的游戏上游与本次发布不同")
        locked_snapshot = baseline["remis_snapshot_id"]
        if snapshot_id is not None and snapshot_id != locked_snapshot:
            raise SystemExit("Android 发布锁定的 Remis 快照与本次发布不同")
        for path in CORE_PATHS:
            if git(repo, "show", f"{commit}:{path}") != git(repo, "show", f"{baseline['core_sha']}:{path}"):
                raise SystemExit(f"Android 的 {path} 与锁定的共用核心提交不同")
        return locked_snapshot

    if (baseline["upstream_ref"], baseline["upstream_sha"], baseline["desktop_sha"]) != (
        upstream_ref, upstream_sha, desktop_sha
    ):
        raise SystemExit("Android 源码锁定的上游和桌面汉化输入与本次发布不同")
    for path in ("localization/hardcoded_zh.json", "scripts/inject_hardcoded.py"):
        if git(repo, "show", f"{commit}:{path}") != git(repo, "show", f"{desktop_sha}:{path}"):
            raise SystemExit(f"Android 的 {path} 与锁定的桌面提交不同")
    return snapshot_id


def signing_config(publish: bool) -> tuple[Path, str] | None:
    values = [os.environ.get(key) for key in SIGNING_VARS]
    if not any(values) and not publish:
        return None
    if not all(values):
        raise SystemExit(f"Android 发布签名需要设置 {', '.join(SIGNING_VARS)}")
    keystore = Path(values[0]).resolve()
    if not keystore.is_file():
        raise SystemExit("Android 签名密钥库不存在")
    if publish and values[1].lower() == "androiddebugkey":
        raise SystemExit("正式 Android 发布需要项目的发行密钥")
    return keystore, values[1]


def build_tools() -> Path:
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if not sdk:
        raise SystemExit("Android 构建需要设置 ANDROID_HOME 或 ANDROID_SDK_ROOT")
    installed = (Path(sdk).resolve() / "build-tools").glob("*")
    versions = [path for path in installed if re.fullmatch(r"\d+\.\d+\.\d+", path.name)]
    for tools in sorted(versions, key=lambda path: tuple(map(int, path.name.split("."))), reverse=True):
        if all(Path(sdk_tool(tools, name)).is_file() for name in ("aapt", "apksigner")):
            return tools
    raise SystemExit("Android 构建需要安装含 aapt 和 apksigner 的 SDK Build Tools")


def sdk_tool(tools: Path, name: str) -> str:
    extension = (".bat" if name == "apksigner" else ".exe") if os.name == "nt" else ""
    return str(tools / (name + extension))


def verify_apk(apk: Path, tools: Path, data: Path, app: Path, *, signed: bool) -> dict:
    prefix = "assets/endless-sky-data/"
    with zipfile.ZipFile(apk) as archive:
        corrupt = archive.testzip()
        if corrupt:
            raise SystemExit(f"APK 含有损坏条目：{corrupt}")
        for rel in ("data/Ubuntu-Regular.ttf", "data/SourceHanSansCN-Regular.otf", "shaders/font.vert"):
            if archive.read(prefix + rel) != (app.parents[1] / rel).read_bytes():
                raise SystemExit(f"APK 含有过期文件：{rel}")
        for translated in sorted(data.rglob("*.txt")):
            rel = translated.relative_to(data).as_posix()
            expected = app / "interfaces.zh.txt" if rel == "_ui/interfaces.txt" else translated
            if archive.read(prefix + "data/" + rel) != expected.read_bytes():
                raise SystemExit(f"APK 的译文与锁定输入不同：{rel}")
        for abi in ABIS:
            native = archive.read(f"lib/{abi}/libmain.so")
            if b"FT_New_Memory_Face" not in native:
                raise SystemExit(f"{abi} 的 CJK 渲染库缺少 FreeType")
    badging = subprocess.check_output([sdk_tool(tools, "aapt"), "dump", "badging", str(apk)], text=True, encoding="utf-8")
    package = re.search(r"^package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'", badging, re.M)
    if not package or package[1] != PACKAGE:
        raise SystemExit("APK 包名与中文 Android 发行标识不同")
    details = {"application_id": package[1], "version_code": int(package[2]), "version_name": package[3], "abis": list(ABIS)}
    if signed:
        signature = subprocess.check_output(
            [sdk_tool(tools, "apksigner"), "verify", "--print-certs", str(apk)],
            text=True, encoding="utf-8",
        )
        certificate = re.search(r"certificate SHA-256 digest: ([a-fA-F0-9]{64})", signature)
        if not certificate:
            raise SystemExit("无法读取 APK 签名证书指纹")
        details["certificate_sha256"] = certificate[1].lower()
    return details


def build_android(repo: Path, commit: str, baseline: dict, data: Path, out_dir: Path, version: str,
                  signing: tuple[Path, str] | None, tools: Path) -> tuple[Path, Path, dict]:
    with tempfile.TemporaryDirectory(prefix="es-android-") as temp:
        checkout = Path(temp) / "mobile"
        subprocess.run(["git", "clone", "--shared", "--no-checkout", str(repo), str(checkout)], check=True)
        # SDL 2.0.20 embeds origin in a C string. Use the public URL so Windows
        # backslashes in the local clone path cannot become C escape sequences.
        subprocess.run(
            ["git", "-C", str(checkout), "remote", "set-url", "origin", MOBILE_REPO_URL + ".git"], check=True
        )
        subprocess.run(
            ["git", "-C", str(checkout), "-c", "core.symlinks=false", "checkout", "--detach", commit], check=True
        )
        android = checkout / "android"
        app = android / "app"
        subprocess.run([sys.executable, str(app / "prepare_assets.py"), "--zh", str(data)], cwd=app, check=True)
        injector = [sys.executable, str(checkout / "scripts" / "inject_hardcoded.py")]
        report_file = Path(temp) / "injection.json"
        try:
            subprocess.run(injector + ["--strict", "--report-json", str(report_file)], cwd=checkout, check=True)
            gradlew = android / ("gradlew.bat" if os.name == "nt" else "gradlew")
            subprocess.run([str(gradlew), "assembleRelease", "--console=plain"], cwd=android, check=True)
        finally:
            if (checkout / "scripts" / ".injected_state.json").exists():
                subprocess.run(injector + ["--restore"], cwd=checkout, check=True)
        report = json.loads(report_file.read_text(encoding="utf-8"))
        return package_android(repo, commit, baseline, data, out_dir, version, signing, tools, checkout, report)


def package_android(repo: Path, commit: str, baseline: dict, data: Path, out_dir: Path, version: str,
                    signing: tuple[Path, str] | None, tools: Path, checkout: Path, report: dict) -> tuple[Path, Path, dict]:
    if git(checkout, "rev-parse", "HEAD").decode().strip() != commit or report["failed_entries"]:
        raise SystemExit("Android 源码提交或注入报告与发布输入不同")
    app = checkout / "android" / "app"
    apk = app / "build" / "outputs" / "apk" / "release" / "app-release-unsigned.apk"
    stage_apk = checkout.parent / "release.apk"
    if signing:
        keystore, alias = signing
        subprocess.run([
            sdk_tool(tools, "apksigner"), "sign", "--ks", str(keystore), "--ks-key-alias", alias,
            "--ks-pass", "env:ES_ANDROID_STORE_PASS", "--key-pass", "env:ES_ANDROID_KEY_PASS",
            "--out", str(stage_apk), str(apk),
        ], check=True)
    else:
        stage_apk = apk
    details = verify_apk(stage_apk, tools, data, app, signed=signing is not None)
    if not details["version_name"].startswith(baseline["upstream_ref"][1:] + "-"):
        raise SystemExit("APK 版本号与上游基线不同")
    patch = git(repo, "diff", "--binary", "--full-index", "--no-ext-diff", baseline["mobile_sha"], commit, "--")
    source = out_dir / f"EndlessSky-{version}-zh-CN-android-source.zip"
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("android-cn.patch", patch)
        archive.writestr("README.txt", (
            f"Base source: {MOBILE_REPO_URL}/tree/{baseline['mobile_sha']}\n"
            f"Android CN source commit: {commit}\n"
            f"Check out the base SHA and run git apply --binary android-cn.patch.\n"
            f"Use the data/ directory from EndlessSky-{version}-zh-CN-data.zip.\n"
            "With Java 21 and the Android SDK/NDK installed, run:\n"
            "  python android/app/prepare_assets.py --zh /path/to/data\n"
            "  python scripts/inject_hardcoded.py --strict\n"
            "  cd android && ./gradlew assembleRelease\n"
            "Restore the sources afterwards with python scripts/inject_hardcoded.py --restore from the repository root.\n"
        ))
    suffix = "" if signing else "-unsigned"
    output = out_dir / f"EndlessSky-{version}-zh-CN-android{suffix}.apk"
    shutil.copyfile(stage_apk, output)
    details.update(
        baseline, source_commit=commit, signed=signing is not None,
        interfaces_sha256=hashlib.sha256((app / "interfaces.zh.txt").read_bytes()).hexdigest(),
        hardcoded_injection={key: report[key] for key in ("matched_entries", "total_entries", "failed_entries")},
    )
    return output, source, details
