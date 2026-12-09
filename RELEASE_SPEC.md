# Endless Sky 简体中文本地化发布规范（Release Specification）

本文档定义 `SoluteToNight/endless-sky-CN` 的版本管理、制品命名、目录结构、AgenticRemis 译文导出对接以及可复用的本地一键发布流程。

---

## 1. 架构原则与权威边界

| 资产类型 | 权威位置 | 版本管理方式 |
|---|---|---|
| CJK 渲染引擎源码与字体 | `endless-sky-CN` Git 仓库（`source/`、`shaders/`、`data/*.ttf|otf`） | 随分支/Tag 严格锁定 |
| 硬编码 C++ 汉化字典 | `endless-sky-CN/localization/hardcoded_zh.json` | 随分支/Tag 纳入 Git 统一对齐 |
| UI 界面译文（`_ui`） | `endless-sky-CN/localization/zh_ui/` | 随分支/Tag 纳入 Git 统一对齐 |
| 硬编码注入与发布脚本 | `endless-sky-CN/scripts/` | 随分支/Tag 纳入 Git |
| 游戏主数据译文（剧情/舰船/星系等） | `AgenticRemis`（本地 HTTP API `http://127.0.0.1:1453`） | 通过 `/api/agent/endless-sky/package-release` 固定英文和译文快照，复建使用原快照 ID |

每个维护分支的 `localization/baseline.json` 记录对应的上游完整 SHA、UI 覆盖范围、硬编码迁移结果，以及 `zh_ui`、映射表和注入脚本的 Git blob SHA-256。出包前核对清单和实际提交。比较历史版本时，以各自上游的 `data/_ui` 为结构基准，翻译显示字段，保留节点键、条件、命令、占位符和布局。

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

> **2026 年上游 Release Tag 清单（共 5 个）**：
> `v0.11.0`（2026-01-31）、`v0.11.1`（2026-04-25）、`v0.11.2`（2026-06-27）、`v0.11.3`（2026-09-26）、`v0.11.4`（2026-10-31），另加滚动版 `continuous-cn`。

---

## 3. 标准制品清单（每版本 5 大制品 + 2 个清单）

每个 Release 统一发布以下资产（Windows x64 目标平台）；所有完整便携包与安装程序在 `cmake --install` / 压缩 / `cpack` 之前均已将完整中文 `data/`（Remis 导出的对齐译文 + 该版本 `localization/zh_ui/*` 覆盖到 `data/_ui/`）打包内置：

| # | 文件名 | 类型 | 内部结构与说明 |
|---|---|---|---|
| 1 | `EndlessSky-<ver>-zh-CN-data.zip` | 独立译文覆盖包 | 根目录含 `data/`（Remis 导出的对齐译文 + 该版本 `localization/zh_ui/*` 覆盖到 `data/_ui/`）与 `release_package_manifest.json`。适用于已有 CJK 引擎的玩家直接覆盖游戏 `data/` 目录。 |
| 2 | `EndlessSky-<ver>-zh-CN-win64-hardcoded.zip` | 硬编码注入版便携包 | CJK 引擎 + `inject_hardcoded.py` 注入后的 `Endless Sky.exe` + 完整中文 `data/`（含 `_ui` 与字体）+ DLL + 完整游戏资源。 |
| 3 | `EndlessSky-<ver>-zh-CN-win64-hardcoded-setup.exe` | 硬编码注入版安装程序 | 与 #2 完全一致内容的 NSIS 安装程序（CPack 生成）。 |
| 4 | `EndlessSky-<ver>-zh-CN-win64-clean.zip` | 无硬编码注入版便携包 | 纯净英文 C++ 源码编译的 CJK 引擎 + 完整中文 `data/`（含 `_ui` 与字体）+ DLL + 完整游戏资源。 |
| 5 | `EndlessSky-<ver>-zh-CN-win64-clean-setup.exe` | 无硬编码注入版安装程序 | 与 #4 完全一致内容的 NSIS 安装程序（CPack 生成）。 |
| 6 | `SHA256SUMS.txt` | 校验文件 | 上述全部制品的 SHA-256 校验和。 |
| 7 | `release-manifest.json` | 机器可读元数据 | 记录上游 Ref/SHA、汉化 Ref/SHA、Remis 覆盖率与分层命中数、硬编码注入命中率、`_ui` 覆盖列表及所有制品的校验和与大小。 |

> **为什么默认不发布插件化译文包（`-plugin.zip`）**：Endless Sky 的插件机制对原版 `data/` 采用叠加合并而非覆盖，将整套译文作为插件加载会触发数千条 `Duplicate definition of mission` 告警以及描述/词库/开局项中英双语追加。`build_release.py` 仅保留 `--include-plugin` 作为实验性开关，标准发布统一采用 **覆盖原文包（`-data.zip`）** 与 **预置中文 `data/` 的完整便携包/安装程序**。

---

## 4. 端到端发布流水线

发布脚本由两部分组成：
- 核心编排器：`scripts/build_release.py`（纯 Python 标准库，无第三方依赖）
- PowerShell 入口：`scripts/release.ps1`（自动配置 MSYS2 `ucrt64`、`makensis`、Python 与 UTF-8 控制台）

### 4.1 流水线阶段
1. **环境预检**：校验 Git 仓库、Remis 服务（`GET /api/agent/preflight`）、`cmake`/`ninja`/`cpack`/`makensis`/`x86_64-w64-mingw32-g++`。
2. **Remis 译文导出**：从 `--upstream-ref` 解析完整 SHA，与 `--build-ref` 的汉化清单交叉核对，再将 SHA 传给 Remis。导出保存目标原文和译文的快照 ID、两个 ZIP 和分层命中统计。使用 `-SnapshotId` 可重建同一输入，`-OutputRoot` 指向独立复建目录。Remis 覆盖率仅统计 UI 覆盖前、可提取的源条目。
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

## 5. 常用命令速查

### 5.1 本地构建滚动最新 Commit 版（`continuous-cn`）
```powershell
# 仅本地出包验收（不推送 GitHub）
./scripts/release.ps1 -BuildRef feature/cjk-localization -UpstreamRef master -ReleaseTag continuous-cn -VersionLabel continuous -Prerelease

# 验收无误后推送至 GitHub Release（草稿或正式）
./scripts/release.ps1 -BuildRef feature/cjk-localization -UpstreamRef master -ReleaseTag continuous-cn -VersionLabel continuous -Prerelease -Publish
```

### 5.2 本地构建某个正式稳定版（例如 `v0.11.4`）
```powershell
# 历史一次性补发版直接以对应 Release Tag 作为 BuildRef
./scripts/release.ps1 -BuildRef v0.11.4-cn -UpstreamRef v0.11.4 -ReleaseTag v0.11.4-cn -VersionLabel v0.11.4

# 附带自动推送 Release（先以 Draft 发布确认后公开）
./scripts/release.ps1 -BuildRef v0.11.4-cn -UpstreamRef v0.11.4 -ReleaseTag v0.11.4-cn -VersionLabel v0.11.4 -Publish -Draft
```

### 5.3 仅导出独立译文覆盖包（跳过 C++ 编译，数秒完成）
```powershell
./scripts/release.ps1 -BuildRef v0.11.4-cn -UpstreamRef v0.11.4 -ReleaseTag v0.11.4-cn -VersionLabel v0.11.4 -SkipBuild
```

### 5.4 Android 版本制品

Android 随版本 tag 发布。首个基线由 Endless Sky `v0.11.4`、endless-mobile `64` 和桌面汉化 `v0.11.4-cn` 组成。Android 源码提交内的 `android/app/release-baseline.json` 锁定这三项输入。APK 复用本次发布的 Remis 数据快照和桌面 UI 译文，触控、手柄和存档操作沿用手机版的界面结构及相应中文标签。

从本仓库运行以下命令可构建 Android 和数据覆盖包。移除 `-SkipBuild` 可同时生成 Windows 制品。`-OutputRoot` 应指向新的构建目录。

```powershell
$mobileCommit = git -C ../endless-mobile rev-parse "v0.11.4-cn^{commit}"
./scripts/release.ps1 -BuildRef v0.11.4-cn -UpstreamRef v0.11.4 -ReleaseTag v0.11.4-cn -VersionLabel v0.11.4 -SnapshotId d9d099295a134d8a94bb0fc107bb27190ce2d59c01a38313d548bc56cc26d95c -AndroidRepo ../endless-mobile -AndroidCommit $mobileCommit -OutputRoot ./releases/android-build -SkipBuild
```

- 本地构建使用 JDK 21、Python 3.12 或更新版本、Android SDK Platform 30、SDK Build Tools、CMake 3.22.1 和 NDK 26.3.11579264。将 `JAVA_HOME` 指向 JDK 21，并通过 `ANDROID_HOME` 指定 SDK。可通过 `ES_ANDROID_DEPENDENCY_CACHE` 复用下载的原生依赖归档，脚本会重新核验 SHA-256。
- 本地可构建未签名 APK。正式上传需要项目的长期密钥，使用 `ES_ANDROID_KEYSTORE`、`ES_ANDROID_KEY_ALIAS`、`ES_ANDROID_STORE_PASS` 和 `ES_ANDROID_KEY_PASS`。升级时沿用包名 `com.github.thewierdnut.endless_mobile.zh` 和同一签名证书，并递增 Android `versionCode`。
- Android 输出包含同时支持 ARM64 和 ARMv7 的 APK、对应公开源码基线的二进制补丁与复建说明。APK 使用普通 ZIP 资源，源码包与 APK 一起纳入发布清单和校验和。已有桌面 Release 时，新一轮合并发布可使用版本修订号，例如 `v0.11.4-cn.1` 和文件名版本 `v0.11.4-r1`。
- 更新 Android 基线时，先确认 endless-mobile 的版本 tag 已合入目标桌面 tag。移植 CJK 渲染并验证 GLES 3.0 纹理格式（`TextureAtlas` 必须使用 sized `GL_R8`）、APK 字体读取、触控界面（含 `compact_layout` 插件界面译文）、存档与双 ABI，且**必须经真机验证**（模拟器可能宽松放行非规范 GLES 调用），之后再更新锁定文件。

2026 年 12 月 8 日的合并试验中，endless-mobile `64` 与 `v0.11.4-cn` 有 4 个冲突文件。手机版 `continuous`（`e5c9024fe`）与桌面 `continuous-cn`（`6b95064e4`）有 30 个冲突文件，涉及输入、存档、地图和渲染。手机版自己的滚动 tag 当时比 `64` 只多 1 个提交，桌面滚动版的上游基线比 `v0.11.4` 多 100 个提交。跟随桌面滚动版需要维护这部分移植并重复回归。

桌面仓库仅常驻 `master` 与 `feature/cjk-localization` 两条分支；Android 仓库（`endless-mobile`）采用完全一致的**单主线 + Release Tag** 模型，仅常驻 `android`（纯上游镜像）与 `cjk-android`（滚动安卓汉化主线）两条分支，不保留常驻 `release/*` 分支。每次正式发布沿各自汉化主线向前维护并在对齐提交上直接打附注 Tag `v<X.Y.Z>-cn`。

---

## 6. 环境依赖

- **MSYS2 ucrt64**：`D:\DevEnvs\msys64\ucrt64\bin`（含 `x86_64-w64-mingw32-g++`、`windres`、`objdump`、`makensis`）
  - 安装 NSIS：`D:\DevEnvs\msys64\usr\bin\pacman.exe -S --noconfirm mingw-w64-ucrt-x86_64-nsis`
- **CMake + Ninja + CPack**：已加入系统 PATH
- **Python 3**：标准库即可（`D:\DevEnvs\miniconda3\python.exe`）
- **GitHub CLI (`gh`)**：用于 `--publish` 上传 Release
- **AgenticRemis 后端**：运行于 `http://127.0.0.1:1453`（项目 ID 默认 `e7251e11-329f-4c64-9708-2f7b0fb3a0a3`）
