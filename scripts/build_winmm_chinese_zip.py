#!/usr/bin/env python3
"""
从 AgenticRemis 导出的英文源数据 + 中文译文树 + zh_ui + hardcoded_zh.json
生成兼容原版 Endless Sky + winmm.dll (v7.3.x) 钩子方案的 Chinese.zip 词库包。

输出 ZIP 内部结构（严格遵循 winmm.dll v7.3.x 加载契约）：
  - global.json
  - rules.json
  - entities/planets.json
  - entities/systems.json
  - entities/commodities.json
  - entities/cargo.json
  - panels/<PanelName>.json (29 个面板字典)
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import zipfile
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_COMPAT_DIR = REPO_ROOT / "localization" / "winmm_compat"

# 这些关键字后跟的参数是引擎内部标识符/资源路径，不作为全局自由文本收入 global.json
NON_TEXT_DIRECTIVES = {
    "sprite", "thumbnail", "landscape", "sound", "music", "icon", "shader",
    "pos", "position", "belt", "habitable", "asteroids", "minables", "trade",
    "link", "object", "fleet", "hazard", "arrival", "departure", "invisible",
    "shipyard", "outfitter", "attributes", "add", "remove", "set", "clear",
    "has", "not", "and", "or", "to", "source", "destination", "waypoint",
    "stopover", "npc", "government", "personality", "system", "planet",
    "ship", "outfit", "weapon", "engine", "gun", "turret", "bay", "leak",
    "explode", "final", "color", "swizzle", "category", "series", "index",
    "cost", "mass", "drag", "hull", "shields", "fuel", "bunks", "crew",
    "cargo", "licenses", "license", "require", "give", "take", "payment",
    "fine", "fail", "complete", "offer", "accept", "decline", "defer",
    "visit", "enter", "assist", "board", "kill", "evade", "disable",
    "capture", "provoke", "scan", "action", "branch", "goto", "label",
    "scene", "apply", "choice", "name", "plural", "noun", "display name",
    "word", "phrase", "replace", "mission", "event", "person", "start",
    "star", "galaxy", "wormhole", "effect", "minable", "formation",
    "gamerule", "interface", "box", "button", "active", "visible", "inactive",
    "outline", "bar", "ring", "point", "anchor", "from", "size", "pad",
    "align", "truncate", "dimensions", "bounds", "value", "min", "max",
}

TEXT_DIRECTIVES = {
    "description", "spaceport", "dialog", "log", "title", "message",
    "landing message", "blocked", "tip", "help", "label", "string",
    "summary", "subtitle", "text", "display name", "plural",
}

ASSET_PATH_RE = re.compile(
    r"^(?:ship|outfit|land|scene|effect|projectile|thumbnail|ui|planet|star|asteroid|icon|sound)/"
)
PURE_NUM_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?%?$")
CPP_STRING_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')


def tokenize_es_line(line: str) -> list[tuple[str, bool]]:
    """解析 Endless Sky DataFile 单行，返回 [(token_text, was_quoted), ...]。"""
    tokens: list[tuple[str, bool]] = []
    n = len(line)
    i = 0
    while i < n:
        while i < n and line[i] in (" ", "\t", "\r", "\n"):
            i += 1
        if i >= n or line[i] == "#":
            break
        ch = line[i]
        if ch in ('"', "`"):
            quote = ch
            i += 1
            start = i
            while i < n and line[i] != quote:
                i += 1
            tokens.append((line[start:i], True))
            if i < n and line[i] == quote:
                i += 1
        else:
            start = i
            while i < n and line[i] not in (" ", "\t", "\r", "\n"):
                i += 1
            tokens.append((line[start:i], False))
    return tokens


def line_indent(line: str) -> int:
    count = 0
    for ch in line:
        if ch == "\t":
            count += 1
        else:
            break
    return count


def has_cjk(text: str) -> bool:
    for ch in text:
        code = ord(ch)
        if 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF or 0x3000 <= code <= 0x303F:
            return True
    return False


def is_translatable_token(src: str, zh: str, quoted: bool, directive: str) -> bool:
    if not src or not zh or src == zh:
        return False
    stripped = src.strip()
    if len(stripped) <= 1:
        return False
    # 拒绝 phrase/word 拼接碎片（首尾带空格的片段；注意允许段落缩进用的前导 \t）
    if src.startswith(" ") or src.endswith(" "):
        return False
    if PURE_NUM_RE.match(stripped):
        return False
    if ASSET_PATH_RE.match(stripped):
        return False
    # 译文必须包含中文或全角标点，避免误收结构差异
    if not has_cjk(zh) and not any(c in zh for c in "（），。：；！？“”‘’——……"):
        return False
    # 明确是文本指令，或带引号的字符串直接收录
    if directive in TEXT_DIRECTIVES or quoted:
        return True
    return False


def align_and_extract_file(
    src_text: str,
    zh_text: str,
    rel_path: str,
    global_dict: dict[str, str],
    commodities_dict: dict[str, str],
    cargo_dict: dict[str, str],
) -> None:
    src_lines = [l for l in src_text.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    zh_lines = [l for l in zh_text.splitlines() if l.strip() and not l.lstrip().startswith("#")]

    # 先按首 token + 缩进做结构签名，便于行号微小偏移时仍能精准对齐
    def sig(line: str) -> tuple[int, str, int]:
        ind = line_indent(line)
        toks = tokenize_es_line(line)
        head = toks[0][0] if toks else ""
        return (ind, head, len(toks))

    pairs: list[tuple[str, str]] = []
    if len(src_lines) == len(zh_lines):
        pairs = list(zip(src_lines, zh_lines))
    else:
        src_sigs = [sig(l) for l in src_lines]
        zh_sigs = [sig(l) for l in zh_lines]
        sm = difflib.SequenceMatcher(None, src_sigs, zh_sigs, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    pairs.append((src_lines[i1 + k], zh_lines[j1 + k]))
            elif tag == "replace" and (i2 - i1) == (j2 - j1):
                for k in range(i2 - i1):
                    pairs.append((src_lines[i1 + k], zh_lines[j1 + k]))

    is_commodities_file = rel_path.endswith("commodities.txt")
    in_trade_section = False
    in_phrase_section = False

    for s_line, z_line in pairs:
        s_toks = tokenize_es_line(s_line)
        z_toks = tokenize_es_line(z_line)
        if not s_toks or not z_toks:
            continue

        ind = line_indent(s_line)
        head_s = s_toks[0][0]
        head_z = z_toks[0][0]

        if ind == 0:
            in_phrase_section = (head_s == "phrase")
            if is_commodities_file:
                in_trade_section = (head_s == "trade")

        # phrase 块内多为随机拼接碎片（word），不收入 global.json 以免污染/干扰 winmm.dll
        if in_phrase_section:
            continue

        # 处理单 token 文本行（conversation / dialog / description 续行 / tip 内容 / help 内容 / hail 句子）
        if len(s_toks) == 1 and len(z_toks) == 1:
            st, sq = s_toks[0]
            zt, _ = z_toks[0]
            if is_translatable_token(st, zt, sq, ""):
                global_dict[st] = zt
            continue

        # 处理多 token 行（directive + args）
        if len(s_toks) != len(z_toks):
            continue

        # 若首 token 本身就是被翻译的文本（例如 commodities.txt 里的 commodity 名、interfaces.txt 里的 label 等）
        if head_s == head_z:
            directive = head_s
            for idx in range(1, len(s_toks)):
                st, sq = s_toks[idx]
                zt, _ = z_toks[idx]
                if not is_translatable_token(st, zt, sq, directive):
                    continue
                if directive == "commodity" and is_commodities_file and idx == 1:
                    if in_trade_section:
                        commodities_dict[st] = zt
                    else:
                        cargo_dict[st] = zt
                # 排除非文本指令的引擎 ID（如 mission "xxx" 里的任务内部 ID 不该进 global，但 dialog/description/title 等文本参数要进）
                if directive in NON_TEXT_DIRECTIVES and directive not in TEXT_DIRECTIVES:
                    if directive not in ("label", "button", "commodity", "rating", "cargo"):
                        continue
                global_dict[st] = zt
        else:
            # 首 token 就不同（如 `ratings.txt`、`word` 列表、或 `commodity` 翻译）
            for idx in range(len(s_toks)):
                st, sq = s_toks[idx]
                zt, _ = z_toks[idx]
                if is_translatable_token(st, zt, sq, ""):
                    global_dict[st] = zt


def parse_display_names(
    text: str,
    global_dict: dict[str, str],
    planets_dict: dict[str, str],
    systems_dict: dict[str, str],
) -> dict[str, int]:
    """解析 _ui/display names.txt 中的 tip \"display name: <kind>: <en>\"。"""
    counts: dict[str, int] = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith('tip "display name: '):
            toks = tokenize_es_line(line)
            if len(toks) >= 2 and toks[1][0].startswith("display name: "):
                rest = toks[1][0][len("display name: "):]
                if ": " in rest:
                    kind, en_name = rest.split(": ", 1)
                    # 下一行缩进为译文
                    j = i + 1
                    while j < len(lines) and not lines[j].strip():
                        j += 1
                    if j < len(lines) and lines[j].startswith("\t"):
                        val_toks = tokenize_es_line(lines[j])
                        if val_toks:
                            zh_name = val_toks[0][0]
                            if en_name and zh_name and en_name != zh_name:
                                counts[kind] = counts.get(kind, 0) + 1
                                global_dict[en_name] = zh_name
                                if kind == "planet":
                                    planets_dict[en_name] = zh_name
                                elif kind == "system":
                                    systems_dict[en_name] = zh_name
                    i = j
        i += 1
    return counts


def parse_display_labels(text: str, global_dict: dict[str, str]) -> dict[str, str]:
    """解析 _ui/display labels.txt 中的 tip \"display label: <en>\"。"""
    labels: dict[str, str] = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith('tip "display label: '):
            toks = tokenize_es_line(line)
            if len(toks) >= 2 and toks[1][0].startswith("display label: "):
                en_label = toks[1][0][len("display label: "):]
                j = i + 1
                while j < len(lines) and not lines[j].strip():
                    j += 1
                if j < len(lines) and lines[j].startswith("\t"):
                    val_toks = tokenize_es_line(lines[j])
                    if val_toks:
                        zh_label = val_toks[0][0]
                        if en_label and zh_label and en_label != zh_label:
                            labels[en_label] = zh_label
                            global_dict[en_label] = zh_label
                i = j
        i += 1
    return labels


def unescape_cpp_literal(raw: str) -> str:
    return (
        raw.replace(r"\\", "\\")
        .replace(r'\"', '"')
        .replace(r"\n", "\n")
        .replace(r"\t", "\t")
    )


def parse_hardcoded_zh(
    hardcoded_path: Path,
    global_dict: dict[str, str],
    panels: dict[str, dict[str, str]],
) -> int:
    """从 localization/hardcoded_zh.json 提取 C++ 字符串字面量英中对照。"""
    if not hardcoded_path or not hardcoded_path.is_file():
        return 0
    data = json.loads(hardcoded_path.read_text(encoding="utf-8"))
    entries = data.get("entries", [])
    added = 0
    for entry in entries:
        src_line = entry.get("line", "")
        zh_line = entry.get("zh", "")
        file_rel = entry.get("file", "")
        src_lits = [unescape_cpp_literal(m) for m in CPP_STRING_RE.findall(src_line)]
        zh_lits = [unescape_cpp_literal(m) for m in CPP_STRING_RE.findall(zh_line)]
        if not src_lits or len(src_lits) != len(zh_lits):
            continue
        panel_name = None
        if file_rel.startswith("source/") and file_rel.endswith("Panel.cpp"):
            panel_name = f"panels/{Path(file_rel).stem}.json"
        for s_lit, z_lit in zip(src_lits, zh_lits):
            if not s_lit or s_lit == z_lit or not has_cjk(z_lit):
                continue
            # 跳过 C++ 拼接碎片（首尾空白、含换行/制表符或过短片段；动态拼接句由 rules.json 处理）
            if (
                len(s_lit.strip()) <= 2
                or "\n" in s_lit
                or "\t" in s_lit
                or s_lit.startswith(" ")
                or s_lit.endswith(" ")
            ):
                continue
            if s_lit not in global_dict:
                global_dict[s_lit] = z_lit
                added += 1
            if panel_name and panel_name in panels:
                panels[panel_name][s_lit] = z_lit
    return added


def build_winmm_chinese_zip(
    *,
    source_zip: Path,
    export_dir: Path,
    output_zip: Path,
    compat_dir: Path = DEFAULT_COMPAT_DIR,
    hardcoded_json: Path | None = None,
) -> dict[str, Any]:
    """生成兼容 winmm.dll v7.3.x 的 Chinese.zip 并返回统计摘要。"""
    rules_path = compat_dir / "rules.json"
    panels_seed_path = compat_dir / "panels_seed.json"
    if not rules_path.is_file() or not panels_seed_path.is_file():
        raise SystemExit(
            f"缺少 winmm 兼容基准文件：{compat_dir}（需要 rules.json 与 panels_seed.json）"
        )

    rules: list[dict[str, Any]] = json.loads(rules_path.read_text(encoding="utf-8"))
    panels: dict[str, dict[str, str]] = json.loads(panels_seed_path.read_text(encoding="utf-8"))

    global_dict: dict[str, str] = {}
    planets_dict: dict[str, str] = {}
    systems_dict: dict[str, str] = {}
    commodities_dict: dict[str, str] = {}
    cargo_dict: dict[str, str] = {}

    entities_seed_path = compat_dir / "entities_seed.json"
    if entities_seed_path.is_file():
        entities_seed = json.loads(entities_seed_path.read_text(encoding="utf-8"))
        commodities_dict.update(entities_seed.get("commodities", {}))
        cargo_dict.update(entities_seed.get("cargo", {}))

    # 1. 遍历英文源 ZIP 与 Remis 译文树（含已叠加的 zh_ui）
    aligned_files = 0
    with zipfile.ZipFile(source_zip, "r") as sz:
        src_map: dict[str, str] = {}
        for name in sz.namelist():
            if not name.endswith(".txt"):
                continue
            norm = name[5:] if name.startswith("data/") else name
            src_map[norm] = name

        for zh_file in sorted(export_dir.rglob("*.txt")):
            rel = zh_file.relative_to(export_dir).as_posix()
            if rel in ("_ui/display names.txt", "_ui/display labels.txt"):
                continue
            src_arc = src_map.get(rel)
            if not src_arc:
                continue
            src_text = sz.read(src_arc).decode("utf-8", errors="replace")
            zh_text = zh_file.read_text(encoding="utf-8", errors="replace")
            align_and_extract_file(
                src_text, zh_text, rel, global_dict, commodities_dict, cargo_dict
            )
            aligned_files += 1

    # 2. 解析 _ui/display names.txt（Remis 术语库导出的星球/星系/舰船/装备/政权译名）
    dn_counts: dict[str, int] = {}
    dn_path = export_dir / "_ui" / "display names.txt"
    if dn_path.is_file():
        dn_counts = parse_display_names(
            dn_path.read_text(encoding="utf-8", errors="replace"),
            global_dict,
            planets_dict,
            systems_dict,
        )

    # 3. 解析 _ui/display labels.txt（UI 展示标签）并同步刷新 panels 里的同名键
    dl_path = export_dir / "_ui" / "display labels.txt"
    display_labels: dict[str, str] = {}
    if dl_path.is_file():
        display_labels = parse_display_labels(
            dl_path.read_text(encoding="utf-8", errors="replace"),
            global_dict,
        )
        for panel_dict in panels.values():
            for key in list(panel_dict.keys()):
                if key in display_labels:
                    panel_dict[key] = display_labels[key]

    # 4. 从 hardcoded_zh.json 提取 C++ 显示文本并同步到 global + 对应 panel
    hc_added = parse_hardcoded_zh(hardcoded_json, global_dict, panels) if hardcoded_json else 0

    # 5. 将 panels 中已确认的面板词条补齐到 global（但不覆盖已从 Remis 提取的条目；
    #    MenuPanel 中专用于 credits.txt 滚动区行槽位的替换仅保留在 panels/MenuPanel.json，不外溢到 global.json）
    menu_global_allow = {"No Pilot Loaded", "You have died.", "Welcome to Endless Sky!"}
    for panel_arc, panel_dict in panels.items():
        for en_k, zh_v in panel_dict.items():
            if panel_arc == "panels/MenuPanel.json" and en_k not in menu_global_allow:
                continue
            if en_k not in global_dict and en_k != zh_v:
                global_dict[en_k] = zh_v

    # 6. 写入输出 Chinese.zip
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr(
            "global.json",
            json.dumps(dict(sorted(global_dict.items())), ensure_ascii=False, separators=(",", ":")),
        )
        zf.writestr(
            "rules.json",
            json.dumps(rules, ensure_ascii=False, indent=2),
        )
        for rel_name, mapping in [
            ("entities/planets.json", planets_dict),
            ("entities/systems.json", systems_dict),
            ("entities/commodities.json", commodities_dict),
            ("entities/cargo.json", cargo_dict),
        ]:
            zf.writestr(
                rel_name,
                json.dumps(dict(sorted(mapping.items())), ensure_ascii=False, indent=2),
            )
        for panel_arc, panel_dict in sorted(panels.items()):
            zf.writestr(
                panel_arc,
                json.dumps(dict(sorted(panel_dict.items())), ensure_ascii=False, indent=2),
            )

    template_count = sum(1 for k in global_dict if "<" in k and ">" in k)
    return {
        "aligned_files": aligned_files,
        "global_entries": len(global_dict),
        "template_entries": template_count,
        "display_name_counts": dn_counts,
        "display_labels_count": len(display_labels),
        "hardcoded_extracted": hc_added,
        "entities": {
            "planets": len(planets_dict),
            "systems": len(systems_dict),
            "commodities": len(commodities_dict),
            "cargo": len(cargo_dict),
        },
        "panels": len(panels),
        "rules": len(rules),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="生成兼容原版 Endless Sky + winmm.dll v7.3.x 的 Chinese.zip 词库包"
    )
    parser.add_argument("--source-zip", required=True, type=Path, help="Remis 导出的英文源 data ZIP")
    parser.add_argument("--export-dir", required=True, type=Path, help="Remis 导出的中文数据目录（含已叠加的 _ui）")
    parser.add_argument("--output-zip", required=True, type=Path, help="输出 Chinese.zip 路径")
    parser.add_argument("--compat-dir", type=Path, default=DEFAULT_COMPAT_DIR, help="rules.json 与 panels_seed.json 所在目录")
    parser.add_argument("--hardcoded-json", type=Path, default=None, help="可选：localization/hardcoded_zh.json 路径")
    args = parser.parse_args(argv)

    stats = build_winmm_chinese_zip(
        source_zip=args.source_zip.resolve(),
        export_dir=args.export_dir.resolve(),
        output_zip=args.output_zip.resolve(),
        compat_dir=args.compat_dir.resolve(),
        hardcoded_json=args.hardcoded_json.resolve() if args.hardcoded_json else None,
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
