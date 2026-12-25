# Endless Sky 简体中文本地化发布规范（Release Specification）

本文档定义 `SoluteToNight/endless-sky-CN` 的版本管理、制品命名、目录结构、AgenticRemis 译文导出对接以及可复用的本地一键发布流程。

---

## 1. 架构原则与权威边界

本项目长期并行维护**两条分发路径**，共用同一套 AgenticRemis 译文与 UI 词表、汉化作者署名「园丁号（SoluteToNight）」、开源地址 `https://github.com/SoluteToNight/endless-sky-CN` 与 QQ 交流群 `619684526`：

1. **路径一：`winmm.dll` 插件对应文本包（`EndlessSky-<ver>-zh-CN-winmm-Chinese.zip`）**：面向原版 / Steam 游戏 + 农科院葡萄猪的 `winmm.dll` 汉化插件，在 `localization/winmm_compat/panels_seed.json`（`panels/MenuPanel.json`）与 `rules.json` 中显式保留「插件作者：农科院葡萄猪」署名及共用声明。
2. **路径二：独立源码修改版（`endless-sky-CN` CJK 引擎构建）**：通过 `source/MenuPanel.cpp` + `source/text/DisplayLabel.h` + `localization/zh_ui/display labels.txt`（`tip "credits: notice"`）在原版 `credits.txt` 前加载自有中文声明（不含 `winmm.dll` 插件作者行），保持上游 `credits.txt` 及原作者声明原样不动。

| 资产类型 | 权威位置 | 版本管理方式 |
|---|---|---|
| CJK 渲染引擎源码与字体 | `endless-sky-CN` Git 仓库（`source/`、`shaders/`、`data/*.ttf|otf`） | 随分支/Tag 严格锁定 |
| 硬编码 C++ 汉化字典 | `endless-sky-CN/localization/hardcoded_zh.json` | 随分支/Tag 纳入 Git 统一对齐 |
| UI 界面与开始界面声明译文（`_ui`） | `endless-sky-CN/localization/zh_ui/` | 随分支/Tag 纳入 Git 统一对齐 |
| `winmm.dll` 兼容词库与插件署名配置 | `endless-sky-CN/localization/winmm_compat/` | 随分支/Tag 纳入 Git 统一对齐 |
| 硬编码注入、词库导出与发布脚本 | `endless-sky-CN/scripts/` | 随分支/Tag 纳入 Git |
| 游戏主数据译文（剧情/舰船/星系等） | `AgenticRemis`（本地 HTTP API `http://127.0.0.1:1453`） | 通过 `/api/agent/endless-sky/package-release` 固定英文和译文快照，复建使用原快照 ID |

每个面向发布的汉化提交中的 `localization/baseline.json` 记录对应的上游完整 SHA、UI 覆盖范围、硬编码迁移结果，以及 `zh_ui`、映射表和注入脚本的 Git blob SHA-256。出包前核对清单和实际提交。比较历史版本时，以各自上游的 `data/_ui` 为结构基准，翻译显示字段，保留节点键、条件、命令、占位符和布局。

`localization/zh_ui/display labels.txt` 保存绘制时使用的中文标签。舰船信息、悬浮提示、游戏规则和设置继续使用原始英文键。注入映射仅留需要改写源码显示文本的条目，通过整行及出现次数检查。清单中的 `unmatched_donor_rows` 记录从旧字典出发、当前目标中没有可靠对应点的行，便于区别历史功能差异和待复核文本。

### 核心红线
1. **禁止向 Git 提交注入硬编码中文的 C++ 源码**：所有硬编码注入仅在独立临时 `git worktree` 中于编译前执行，编译后自动还原并清理 worktree。
2. **`localization/` 必须位于 `data/` 之外**：Endless Sky 会递归加载 `data/` 下的全部 `.txt`，因此 `localization/zh_ui/` 仅在打包阶段覆盖到目标产物的 `data/_ui/`，绝不直接放入源码 `data/`。
3. **禁止在主工作树直接覆盖译文**：所有构建、译文叠加与打包操作均在隔离的临时 `git worktree` 与独立输出目录 `releases/<release-tag>/` 下完成，主工作树始终保持干净。

---

## 2. 分支、Tag 与版本号规范

### 2.1 分支模型
```text
master                     ← 纯上游镜像（fast-forward 同步 upstream/master）
feature/cjk-localization   ← 滚动汉化主线（持续向前维护，定期同步上游 master，直接打发版 Tag）
```

> **历史版本说明**：`v0.11.0-cn` 至 `v0.11.4-cn` 为一次性历史补发，以**附注 Tag** 永久锚定对应移植提交，不保留常驻 `release/*` 分支。未来上游发布新版本（如 `v0.11.5`）时，直接在 `feature/cjk-localization` 对齐该上游 Tag 的提交上打 `v0.11.5-cn` Tag；若极少数情况下需对已封版旧 Tag 发热修，临时从该 Tag 切出分支修完打 `v<X.Y.Z>-cn.<rev>` Tag 后删除临时分支。

### 2.2 Git Tag 与 GitHub Release 命名
| 发布通道 | Git Tag | Release 类型 | 产物版本标识 `<ver>` | 说明 |
|---|---|---|---|---|
| 正式稳定版（首次） | `v<X.Y.Z>-cn` | Release | `v<X.Y.Z>` | 对应上游正式 tag（如 `v0.11.4` → `v0.11.4-cn`） |
| 正式稳定版（译文/补丁修订） | `v<X.Y.Z>-cn.<rev>` | Release | `v<X.Y.Z>-r<rev>` | 上游版本不变、仅更新译文或修复时递增 `<rev>`（如 `v0.11.4-cn.1`） |
| 跟随最新 Commit 滚动版 | `continuous-cn` | Pre-release | `continuous` | 始终追踪最新 `feature/cjk-localization`，固定 Tag 与固定下载文件名；精确上游 SHA 与汉化 SHA 记录于 `release-manifest.json` 及 Release Notes |

> **本项目已补发的上游稳定版本（截至 2026-12-11）**：
> `v0.11.0`（2026-01-31）、`v0.11.1`（2026-04-25）、`v0.11.2`（2026-06-27）、`v0.11.3`（2026-09-26）、`v0.11.4`（2026-10-31），另加滚动版 `continuous-cn`。

---

## 3. 标准制品清单（Windows 完整出包）

标准 Windows x64 完整构建输出下列制品；仅导出译文或补做 Android 时，清单只覆盖当次制品，不替代已有的完整发布清单。所有完整便携包与安装程序在 `cmake --install` / 压缩 / `cpack` 之前均已将完整中文 `data/`（Remis 导出的对齐译文 + 该版本 `localization/zh_ui/*` 覆盖到 `data/_ui/`）打包内置：

| # | 文件名 | 类型 | 内部结构与说明 |
|---|---|---|---|
| 1 | `EndlessSky-<ver>-zh-CN-data.zip` | 独立译文覆盖包 | 根目录含 `data/`（Remis 导出的对齐译文 + 该版本 `localization/zh_ui/*` 覆盖到 `data/_ui/`）与 `release_package_manifest.json`。仅供对应 CJK 构建且上游完整 SHA 一致的安装覆盖 `data/`；不确定时在新目录安装完整版。 |
| 2 | `EndlessSky-<ver>-zh-CN-winmm-Chinese.zip` | 原版 `winmm.dll` 兼容词库包 | 由本次 Remis 英文源 ZIP、中文译文树、`_ui` 与 `hardcoded_zh.json` 同步生成的 `winmm.dll v7.3.x` 词库包（含 `global.json`、`rules.json`、`entities/*.json`、`panels/*.json`）。原版/Steam 钩子方案下载后改名为 `Chinese.zip` 放入游戏目录即可；可用 `--skip-winmm-zip` / `-SkipWinmmZip` 跳过。 |
| 3 | `EndlessSky-<ver>-zh-CN-win64-hardcoded.zip` | 硬编码注入版便携包 | CJK 引擎 + `inject_hardcoded.py` 注入后的 `Endless Sky.exe` + 完整中文 `data/`（含 `_ui` 与字体）+ DLL + 完整游戏资源。 |
| 4 | `EndlessSky-<ver>-zh-CN-win64-hardcoded-setup.exe` | 硬编码注入版安装程序 | 与 #3 完全一致内容的 NSIS 安装程序（CPack 生成）。 |
| 5 | `EndlessSky-<ver>-zh-CN-win64-clean.zip` | 无硬编码注入版便携包 | 纯净英文 C++ 源码编译的 CJK 引擎 + 完整中文 `data/`（含 `_ui` 与字体）+ DLL + 完整游戏资源。 |
| 6 | `EndlessSky-<ver>-zh-CN-win64-clean-setup.exe` | 无硬编码注入版安装程序 | 与 #5 完全一致内容的 NSIS 安装程序（CPack 生成）。 |
| 7 | `SHA256SUMS.txt` | 校验文件 | 上述全部制品的 SHA-256 校验和。 |
| 8 | `release-manifest.json` | 机器可读元数据 | 记录上游 Ref/SHA、汉化 Ref/SHA、Remis 覆盖率与分层命中数、winmm 词库统计、硬编码注入命中率、`_ui` 覆盖列表及所有制品的校验和与大小。 |

- Android 可选制品为签名 APK、Android 源码补丁 ZIP；数据包、APK、源码包及清单均从同版锁定输入生成。未发布的本地 APK 不列入公开下载指引。

> **为什么默认不发布插件化译文包（`-plugin.zip`）**：Endless Sky 的插件机制对原版 `data/` 采用叠加合并而非覆盖，将整套译文作为插件加载会触发数千条 `Duplicate definition of mission` 告警以及描述/词库/开局项中英双语追加。`build_release.py` 仅保留 `--include-plugin` 作为实验性开关，标准发布统一采用 **覆盖原文包（`-data.zip`）** 与 **预置中文 `data/` 的完整便携包/安装程序**。

---

## 4. 端到端发布流水线

发布脚本由两部分组成：
- 核心编排器：`scripts/build_release.py`（纯 Python 标准库，无第三方依赖）
- PowerShell 入口：`scripts/release.ps1`（自动配置 MSYS2 `ucrt64`、`makensis`、Python 与 UTF-8 控制台）

### 4.1 流水线阶段
1. **环境预检**：校验 Git 仓库、Remis 服务（`GET /api/agent/preflight`）、`cmake`/`ninja`/`cpack`/`makensis`/`x86_64-w64-mingw32-g++`。
2. **Remis 译文导出**：从 `--upstream-ref` 解析完整 SHA，与 `--build-ref` 的汉化清单交叉核对，再将 SHA 传给 Remis。导出保存目标原文和译文的快照 ID、两个 ZIP 和分层命中统计。传入 `-SnapshotId` 复建时，Remis 返回的快照 ID 必须与请求完全一致，否则停止。用 `-OutputRoot` 指向独立复建目录。Remis 覆盖率仅统计 UI 覆盖前、可提取的源条目。
3. **UI 译文叠加与独立译文包构建**：
   - 将目标 `--build-ref` 中的 `localization/zh_ui/*.txt` 覆盖到导出树的 `_ui/`；
   - 打包 `EndlessSky-<ver>-zh-CN-data.zip`（如显式传入 `--include-plugin` 才额外生成实验性插件包）。
4. **隔离 Worktree 双变体编译与打包**：
   - 使用 `git worktree add --detach` 在仓库 `.release-worktrees/`（已加入 `.gitignore`）下创建带本次发布标识的独立目录，检出 `--build-ref`；
   - 将中文译文树叠加到该临时 worktree 的 `data/`（保证 `cmake --install` 与 `cpack` 打包出的安装程序均内含完整中文 `data/`）；
   - **Clean 变体**：配置（可复用主仓库 `build/mingw` vcpkg 依赖缓存）→ 编译 → `cmake --install` → 打包 `-win64-clean.zip` → `cpack -G NSIS` 生成 `-win64-clean-setup.exe`；
   - **Hardcoded 变体**：运行 `scripts/inject_hardcoded.py --report-json ...`（`try/finally --restore` 保护）→ 增量编译（仅重编被注入的少数 `.cpp`）→ `cmake --install` → 打包 `-win64-hardcoded.zip` → `cpack -G NSIS` 生成 `-win64-hardcoded-setup.exe`；
   - 自动清理临时 worktree（可通过 `--keep-worktree` 保留用于排障）。
5. **清单与校验和生成**：输出 `SHA256SUMS.txt`、`release-manifest.json`、`RELEASE_NOTES.md`。
6. **GitHub Release 发布（可选 `--publish`）**：
   - 版本发布使用独立 tag。已发布版本有新源码或译文时，递增 `-cn.<rev>`。
   - 只有滚动版 `continuous-cn` 会移动 tag 并替换同名附件。滚动版每次均保存输入快照及哈希。

---

## 5. 已核实的发布基线与复建命令（2026-12-11）

| 轨道 | 上游 | 桌面汉化 | Android | 已核实状态 |
| --- | --- | --- | --- | --- |
| 12 月 10 日滚动构建 `continuous-cn` | `master` @ `8d2a587513f1013887064d196c4fde668b51b98c` | `96519994aaaf8250bcf5c1a5b2773bc21b556946` | 不适用 | 本机有 Windows 与独立译文制品；滚动 Tag 以后可能移动。 |
| 稳定发布 `v0.11.4-cn.1`（文件版本 `v0.11.4-r1`） | `v0.11.4` @ `406661ebc4920816d02ac66e7e89e18554cfe0c8` | `ad4ed22381c81dcd6ce7347369339b3b0901f9f7` | `48c00ebedf773ce6e7af955e736df02f161f6a60`（上游移动版 `64`、包版本 `0.11.4-65-zh`） | [Windows 与译文包已公开](https://github.com/SoluteToNight/endless-sky-CN/releases/tag/v0.11.4-cn.1)；Android 本地出包、验签和 SHA-256 核对完成，[公开附件](https://github.com/SoluteToNight/endless-sky-CN/releases/expanded_assets/v0.11.4-cn.1)未列 APK。 |

以上是已核实的构建记录。`v0.11.0-cn` 至 `v0.11.4-cn` 保留为历史发布，不是新的发布命令目标。稳定 Windows 和本地 Android r1 使用同一 Remis 快照。复建前先看本地 `release-manifest.json`；只复核现有 APK 时不必重编。

### 5.1 完整 Windows 稳定版复建（本地，不推送）

```powershell
$snapshot = '2500c3e951976fc8e2da6eed855fb957ad1259dba64c32e36acc2892a4036c64'
$out = './releases/rebuild-r1-windows-' + [guid]::NewGuid().ToString('N')
./scripts/release.ps1 -BuildRef v0.11.4-cn.1 -UpstreamRef v0.11.4 -ReleaseTag v0.11.4-cn.1 -VersionLabel v0.11.4-r1 -SnapshotId $snapshot -OutputRoot $out
```

只复建译文覆盖包时给上面的调用追加 `-SkipBuild`，不要传 Android 参数。脚本把产物写到 `<OutputRoot>/<ReleaseTag>`；每次使用新的输出根目录，不覆盖正式产物。

### 5.2 滚动构建（本地，不推送）

复建 12 月 10 日的滚动包时使用已记录的完整 SHA，而不是今天的分支头。

```powershell
$snapshot = 'c4d9be9f3d1f05e1966225c3337813163983392fc20fe5ba35cf7f238f937d76'
$out = './releases/rebuild-continuous-' + [guid]::NewGuid().ToString('N')
./scripts/release.ps1 -BuildRef 96519994aaaf8250bcf5c1a5b2773bc21b556946 -UpstreamRef 8d2a587513f1013887064d196c4fde668b51b98c -ReleaseTag continuous-cn -VersionLabel continuous -SnapshotId $snapshot -OutputRoot $out
```

构建新的滚动版时，换成此次已核对的上游和汉化提交；命令会检查 `localization/baseline.json` 与它们一致。只有在需要复建旧输入时使用旧快照。

### 5.3 Android 稳定版复建（本地，不推送）

Android 提交里的 `android/app/release-baseline.json` 决定构建输入。格式 2 锁定移动上游 SHA、共用核心 SHA、游戏数据上游 SHA 和 Remis 快照 ID。脚本核对移动上游和共用核心的 Git 祖先关系、显式锁定的共用文件、Android 提交里的 UI 与注入映射，以及快照回执。Android 独立构建直接从 Android 提交取得汉化输入。

```powershell
$mobileCommit = (git -C ../endless-mobile rev-parse cjk-android).Trim()
$out = './releases/rebuild-android-' + [guid]::NewGuid().ToString('N')
./scripts/release.ps1 -AndroidRepo ../endless-mobile -AndroidCommit $mobileCommit -ReleaseTag v0.11.4-cn.1 -VersionLabel v0.11.4-r1 -OutputRoot $out -SkipBuild
```

格式 2 配套发行可同时指定桌面和 Android 提交。两端必须采用相同的数据上游、Remis 快照和 UI 覆盖，各自的程序与编译期注入来自自己的锁定提交。独立 Android 构建把 APK、数据包和源码补丁写到本地，补发到已有 Release 按第 5.4 节核对。

以下命令用于格式 1 的历史 Android 提交 `48c00ebed`，这类快照仍按原桌面 SHA 重建：

```powershell
$mobileCommit = '48c00ebedf773ce6e7af955e736df02f161f6a60'
$snapshot = '2500c3e951976fc8e2da6eed855fb957ad1259dba64c32e36acc2892a4036c64'
$out = './releases/rebuild-r1-android-' + [guid]::NewGuid().ToString('N')
./scripts/release.ps1 -BuildRef v0.11.4-cn.1 -UpstreamRef v0.11.4 -ReleaseTag v0.11.4-cn.1 -VersionLabel v0.11.4-r1 -SnapshotId $snapshot -AndroidRepo ../endless-mobile -AndroidCommit $mobileCommit -OutputRoot $out -SkipBuild
```

- `-SkipBuild` 只跳过 Windows。传入 `-AndroidCommit` 后 Android 仍会通过 Gradle/CMake 构建。需要一起构建 Windows 时去掉 `-SkipBuild`。
- Android 环境：JDK 21、Python 3.12 或更新版本、Android Platform 30、Build Tools、CMake 3.22.1 和 NDK 26.3.11579264。设置 `JAVA_HOME` 和 `ANDROID_HOME`；`ES_ANDROID_DEPENDENCY_CACHE` 可指向原生依赖压缩包缓存，脚本会验 SHA-256。
- 不配置签名可生成未签名本地包。本地签名和正式发布均使用项目签名配置 `ES_ANDROID_KEYSTORE`、`ES_ANDROID_KEY_ALIAS`、`ES_ANDROID_STORE_PASS`、`ES_ANDROID_KEY_PASS`，不把密钥或口令放进仓库。升级保持包名 `com.github.thewierdnut.endless_mobile.zh` 和同一证书、递增 `versionCode`。
- 验收：APK 压缩条目、ARM64/ARMv7、FreeType、字体、触控（包括 `compact_layout`）、存档、GLES 3.0 中文图集 `GL_R8`；对正式补发包再做真机和升级回归。源码补丁、APK、清单和校验和一起留档。

### 5.4 上传与本地构建分开

- 上述命令不带 `-Publish`，不创建或推送远端引用。另行确认发布目标时，若要发新稳定修订，先选未使用的 `-cn.<rev>` 并配套 `vX.Y.Z-r<rev>`。已存在的稳定 Release 会被自动发布器拒绝，不用老 Tag 复发。
- `-Publish -Draft` 也会推 Git tag，再创建 GitHub 草稿；它不是本地预演。滚动 `continuous-cn` 为唯一会移动 Tag 并覆写同名附件的自动发布通道。
- 如果决定补同一个已发布稳定版的 Android 附件，先用现有签名包验收，另行核对拟追加的 APK、源码及 Android 专用校验/清单与公开稳定版输入一致；不要直接重跑稳定 Tag 的 `-Publish`，也不要用 Android-only 清单覆盖原 Windows 清单。

---

## 6. 环境依赖

- **MSYS2 ucrt64**：`D:\DevEnvs\msys64\ucrt64\bin`（含 `x86_64-w64-mingw32-g++`、`windres`、`objdump`、`makensis`）
  - 安装 NSIS：`D:\DevEnvs\msys64\usr\bin\pacman.exe -S --noconfirm mingw-w64-ucrt-x86_64-nsis`
- **CMake + Ninja + CPack**：已加入系统 PATH
- **Python 3**：标准库即可（`D:\DevEnvs\miniconda3\python.exe`）
- **GitHub CLI (`gh`)**：用于 `--publish` 上传 Release
- **AgenticRemis 后端**：运行于 `http://127.0.0.1:1453`（项目 ID 默认 `e7251e11-329f-4c64-9708-2f7b0fb3a0a3`）
