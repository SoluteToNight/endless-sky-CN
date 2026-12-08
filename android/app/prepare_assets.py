#!/usr/bin/env python3
"""Stage version-matched Remis data and the Android assets in an isolated checkout."""

import argparse
import hashlib
import os
import tarfile
import urllib.request
import shutil
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parents[1]
ASSETS = APP_DIR / "src" / "main" / "assets" / "endless-sky-data"

# Directories that are copied verbatim from the repo root into the assets tree.
ASSET_DIRS = ["shaders"]
ASSET_FILES = ["credits.txt"]

# Placeholders that only need materializing once, from a git checkout that stored
# them as one-line text files. Maps destination -> target, relative to APP_DIR.
LINK_PLACEHOLDERS = {
    "jni/src/SDL2": "jni/src/SDL2-2.0.20/include",
    "src/main/java/org/libsdl":
        "jni/src/SDL2-2.0.20/android-project/app/src/main/java/org/libsdl",
    "src/main/res/mipmap-hdpi/ic_launcher.png": "icons/icon_128x128.png",
    "src/main/res/mipmap-mdpi/ic_launcher.png": "icons/icon_48x48.png",
    "src/main/res/mipmap-xhdpi/ic_launcher.png": "icons/icon_128x128.png",
    "src/main/res/mipmap-xxhdpi/ic_launcher.png": "icons/icon_256x256.png",
    "src/main/res/mipmap-xxxhdpi/ic_launcher.png": "icons/icon_256x256.png",
}

SKIP_DIRS = {".translation_memory_backups", ".git"}


DEPENDENCIES = {
    "libjpeg-turbo": ("https://downloads.sourceforge.net/project/libjpeg-turbo/2.1.3/libjpeg-turbo-2.1.3.tar.gz",
                      "467b310903832b033fe56cd37720d1b73a6a3bd0171dbf6ff0b620385f4f76d0"),
    "libpng": ("https://download.sourceforge.net/libpng/libpng-1.6.37.tar.gz",
               "daeb2620d829575513e35fecc83f0d3791a620b9b93d800b763542ece9390fb4"),
    "SDL2": ("https://www.libsdl.org/release/SDL2-2.0.20.tar.gz",
             "c56aba1d7b5b0e7e999e4a7698c70b63a3394ff9704b5f6e1c57e0c16f04dd06"),
    "freetype": ("https://downloads.sourceforge.net/project/freetype/freetype2/2.13.2/freetype-2.13.2.tar.gz",
                 "1ac27e16c134a7f2ccea177faba19801131116fd682efc1f5737037c5db224b5"),
}


def prepare_dependencies() -> None:
    cache = Path(os.environ.get("ES_ANDROID_DEPENDENCY_CACHE", APP_DIR / "dependencies"))
    for name, (url, expected) in DEPENDENCIES.items():
        archive = cache / f"{name}.tar.gz"
        if archive.is_file():
            content = archive.read_bytes()
        else:
            with urllib.request.urlopen(url, timeout=90) as response:
                content = response.read()
        if hashlib.sha256(content).hexdigest() != expected:
            raise SystemExit(f"依赖校验失败：{archive}")
        if not archive.is_file():
            cache.mkdir(parents=True, exist_ok=True)
            archive.write_bytes(content)
        with tarfile.open(archive) as source:
            source.extractall(APP_DIR / "jni" / "src", filter="data")


def is_placeholder(path: Path) -> bool:
    """True for a git symlink stored as a short one-line text file.

    Binary files that happen to be small (a 48px PNG) must not be mistaken for
    one, so the content has to be plain ASCII text.
    """
    if not path.is_file() or path.stat().st_size >= 512:
        return False
    try:
        text = path.read_bytes().decode("ascii")
    except UnicodeDecodeError:
        return False
    return len(text.splitlines()) == 1 and ("/" in text or "\\" in text)


def resolve_target(target: str) -> Path:
    """A placeholder target is relative to its own directory; ours are all
    reachable from either the app directory or the repository root."""
    under_app = APP_DIR / target
    return under_app if under_app.exists() else REPO_ROOT / target


def copy_tree(src: Path, dst: Path) -> int:
    count = 0
    for entry in sorted(src.iterdir()):
        if entry.name == "release_package_manifest.json":
            continue
        if entry.is_dir():
            if entry.name in SKIP_DIRS:
                continue
            count += copy_tree(entry, dst / entry.name)
        else:
            (dst / entry.name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(entry, dst / entry.name)
            count += 1
    return count


def replace_with_dir(src: Path, dst: Path) -> int:
    if dst.is_symlink():
        dst.unlink()
    elif dst.is_file():
        dst.unlink()
    elif dst.is_dir():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    return copy_tree(src, dst)


def materialize_placeholders() -> None:
    for rel, target in LINK_PLACEHOLDERS.items():
        dest = APP_DIR / rel
        if dest.exists() and not is_placeholder(dest):
            continue
        src = resolve_target(target)
        if not src.exists():
            raise SystemExit(f"无法装配 {rel}，缺少 {target}，请先安装编译依赖")
        if dest.exists():
            dest.unlink()
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dest)
        else:
            shutil.copy2(src, dest)
        print(f"  {rel} <- {target}")


def main() -> int:
    parser = argparse.ArgumentParser(description="组装打进 APK 的资源")
    parser.add_argument("--zh", type=Path, required=True, help="同版 Remis 导出并叠加 UI 后的 data 目录")
    args = parser.parse_args()

    prepare_dependencies()
    print("物化 git 符号链接占位：")
    materialize_placeholders()

    skeleton = REPO_ROOT / "data"
    out_data = ASSETS / "data"
    overlay = args.zh.resolve()
    if not overlay.is_dir() or overlay == skeleton.resolve() or skeleton.resolve() in overlay.parents:
        raise SystemExit(f"无效的 Remis 译文目录：{overlay}")

    replace_with_dir(skeleton, out_data)
    copy_tree(overlay, out_data)
    # The desktop layout cannot replace Android's touch, gamepad and save controls.
    shutil.copy2(APP_DIR / "interfaces.zh.txt", out_data / "_ui" / "interfaces.txt")

    for name in ASSET_DIRS:
        replace_with_dir(REPO_ROOT / name, ASSETS / name)
        print(f"{name}: 已刷新")
    for name in ASSET_FILES:
        shutil.copy2(REPO_ROOT / name, ASSETS / name)
        print(f"{name}: 已刷新")

    return 0


if __name__ == "__main__":
    sys.exit(main())
