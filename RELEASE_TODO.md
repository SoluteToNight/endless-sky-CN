# Endless Sky 简体中文发布工作交接清单（RELEASE TODO）

本文档记录发布规范与自动化流水线建设完成后，留待后续模型/贡献者按序推进的具体任务。所有发布规则与命令均以 [RELEASE_SPEC.md](RELEASE_SPEC.md) 为准。

## 2026-12-08 本地验收与收口

仓库已收口为 **2 条常驻分支（`master` + `feature/cjk-localization`）+ 6 个附注 Release Tag**：`v0.11.0-cn` 至 `v0.11.4-cn` 为一次性历史补发 Tag，`continuous-cn` 指向 `feature/cjk-localization`。六个版本均已补合 `WrappedText.cpp` 丢字修复（移除 `breakableCJK` 分支中覆写汉字首字节的 `text[charStart] = '\0'`）。

| Release Tag | 提交 SHA | 严格注入条目 | 母表中未纳入该版的记录 | Remis 主数据覆盖率 |
| --- | --- | ---: | ---: | ---: |
| `v0.11.0-cn` | `78ff120cf` | 515 | 65 | 79.76% |
| `v0.11.1-cn` | `2a41ca65b` | 566 | 16 | 80.95% |
| `v0.11.2-cn` | `600de543e` | 570 | 13 | 80.89% |
| `v0.11.3-cn` | `dcd83705b` | 581 | 1 | 81.57% |
| `v0.11.4-cn` | `9294ecea8` | 582 | 0 | 81.79% |
| `continuous-cn` | `feature/cjk-localization` | 592 | 1 | 81.66% |

滚动版上游是 `8d2a587513f1013887064d196c4fde668b51b98c`。上表“未纳入”采用各版本 `localization/baseline.json` 的记录，包含旧版本没有对应源码、调用改写后缺少可靠锚点等情况。Remis 主数据覆盖率来自实际项目，剩余条目沿用目标上游原文。UI 使用该版本经过单独验证的覆盖内容。

- Remis 提交 `22bb4c95`。55 项相关测试通过，六个上游原文树逐文件对齐，`v0.11.0` 的原文和译文 ZIP 均可按同一快照 ID 逐字节重建。
- 已修复全部 6 个版本中 `WrappedText.cpp` 在非 CJK 字符（如 `“`、`”`、数字、英文）后紧跟汉字时首字丢失的 Bug。
- **待重出二进制包**：此前 `scratch/es-release-baselines/full-package/v0.11.4-cn/` 的六类试产包早于 `WrappedText.cpp` 修复及 `22bb4c95`（LF 快照），正式发版前需以最新 Tag 重新编译出包。
- 当前验收实例地址为 `http://127.0.0.1:1469`。使用 `release.ps1` 时可传 `-RemisUrl http://127.0.0.1:1469`，并用 `-SnapshotId` 指定保存的快照。Tag 与产物目前在本地。

以下为原始交接清单。当前构建入口、基线和命名以新版规范与上面的验收记录为准。

---

## 已完成的基础设施

- [x] **统一版本管理目录收编**：`localization/hardcoded_zh.json` 与 `localization/zh_ui/`（8 个文件）已迁入 `endless-sky-CN` 仓库（位于 `data/` 之外，避免游戏重复加载）。
- [x] **注入脚本升级**：`scripts/inject_hardcoded.py` 默认读取 `localization/hardcoded_zh.json`，新增 `--mapping`、`--report-json`、`--strict` 参数。
- [x] **发布规范定稿**：`RELEASE_SPEC.md` 明确分支/Tag 命名、6 类制品标准命名、`plugin.txt` 规范与校验清单。
- [x] **一键可复用发布流水线**：`scripts/build_release.py` + `scripts/release.ps1`（隔离 `git worktree` 构建，支持 Remis 导出 + `_ui` 叠加 + `data.zip` + `plugin.zip` + `clean` zip/NSIS + `hardcoded` zip/NSIS + `SHA256SUMS.txt` + `release-manifest.json` + `gh release` 自动上传）。
- [x] **本地打包工具就绪**：MSYS2 `ucrt64` 下已安装 `mingw-w64-ucrt-x86_64-nsis`（`makensis.exe`）。

---

## 待办任务清单（供后续模型按序执行）

### TODO 1：提交基础设施变更并清理主工作树遗留文件
- [ ] 在 `feature/cjk-localization` 分支核对 `git status --short` 并提交：
  - `localization/hardcoded_zh.json`、`localization/zh_ui/*`
  - `scripts/inject_hardcoded.py`、`scripts/build_release.py`、`scripts/release.ps1`
  - `RELEASE_SPEC.md`、`RELEASE_TODO.md`、`SYNC_WORKFLOW.md`、`.gitignore`
- [ ] 核对根目录未跟踪的旧 `zh_ui/`、`zh_ui.zip` 以及零散临时脚本（`check_keys.py`、`fix_messages.py` 等），确认无遗漏后清理或归档，保持工作树干净。

---

### TODO 2：将滚动主线 `feature/cjk-localization` (`continuous-cn`) 对齐至 100%
- [ ] **修复硬编码字典 128 条失配**（当前 `598 / 726` 命中）：
  - 运行检查：`python scripts/inject_hardcoded.py --check`
  - 主要失配集中在 `v0.11.4` 之后上游重构的 `source/ShipInfoDisplay.cpp` 等文件；对照最新源码更新 `localization/hardcoded_zh.json` 直到 `--check` 返回 **0 失败**。
- [ ] **对齐 `localization/zh_ui/` 与最新 `data/_ui/`**：
  - 补译新增文件 `data/_ui/capacities.txt` → `localization/zh_ui/capacities.txt`；
  - 核对 `interfaces.txt`、`tooltips.txt`、`help.txt`、`messages.txt` 相对最新 `master` 的增量键并补译。
- [ ] **正式发布滚动版 `continuous-cn`**：
  ```powershell
  ./scripts/release.ps1 -BuildRef feature/cjk-localization -UpstreamRef master -ReleaseTag continuous-cn -VersionLabel continuous -Prerelease -StrictHardcoded -Publish
  ```

---

### TODO 3：建立 `release/v0.11.4-cn` 分支并发布 `v0.11.4-cn`
- [ ] 基于上游 tag `v0.11.4` (`406661ebc`) 创建维护分支 `release/v0.11.4-cn`：
  - 移植 `feature/cjk-localization` 的 CJK 补丁（实测仅 **2 处** 冲突：`source/text/Font.cpp`、`source/text/Font.h`）；
  - 解决冲突时务必对照 `../汉化改动复现文档.md` 中的检查项（UTF-8 边界、CJK 换行宽度、字体着色器同步、200% 缩放上限、图集容量）。
- [ ] 同步 `localization/` 到该分支，修复 `source/AI.cpp` 的 **1 条** 硬编码失配（当前已命中 `725 / 726`），确保 `python scripts/inject_hardcoded.py --check` 100% 通过。
- [ ] 核对 `localization/zh_ui/` 与 `v0.11.4` 的 `data/_ui/` 完全一致。
- [ ] 运行一键发布（建议先 `-Draft` 验收后再公开）：
  ```powershell
  ./scripts/release.ps1 -BuildRef release/v0.11.4-cn -UpstreamRef v0.11.4 -ReleaseTag v0.11.4-cn -VersionLabel v0.11.4 -StrictHardcoded -Publish -Draft
  ```

---

### TODO 4：批量补发 2026 年其余 4 个上游 Release Tag（`v0.11.3`–`v0.11.0`）

各历史版本实测兼容性基线如下：

| 上游 Tag | 日期 | 上游 SHA | 维护分支 | CJK 移植冲突文件 | 现有 `hardcoded_zh.json` 命中 |
|---|---|---|---|---|---|
| `v0.11.3` | 2026-09-26 | `7aec3be9d` | `release/v0.11.3-cn` | `Font.cpp`, `Font.h` (2) | **719 / 726** (99.0%) |
| `v0.11.2` | 2026-06-27 | `3b92d7944` | `release/v0.11.2-cn` | `CMakeLists.txt`, `Font.cpp`, `Font.h` (3) | **617 / 726** (85.0%) |
| `v0.11.1` | 2026-04-25 | `a619e2f30` | `release/v0.11.1-cn` | `CMakeLists.txt`, `GameData.cpp`, `Font.cpp`, `Font.h` (4) | **612 / 726** (84.3%) |
| `v0.11.0` | 2026-01-31 | `b757bebbb` | `release/v0.11.0-cn` | `CMakeLists.txt`, `GameData.cpp`, `Font.cpp`, `Font.h` (4) | **503 / 726** (69.3%) |

对每个版本执行：
- [ ] 从上游 tag 切出 `release/v0.11.x-cn`，移植 CJK 补丁并解决上表中的 2–4 处冲突；
- [ ] 同步 `localization/`（如追求 100% 硬编码对齐则按该版本源码补齐 `localization/hardcoded_zh.json` 并启用 `-StrictHardcoded`；若采用尽力匹配则直接不加 `-StrictHardcoded`，`release-manifest.json` 会自动记录精确命中率）；
- [ ] 推送维护分支 `git push -u origin release/v0.11.x-cn`；
- [ ] 一键出包并发布：
  ```powershell
  ./scripts/release.ps1 -BuildRef release/v0.11.3-cn -UpstreamRef v0.11.3 -ReleaseTag v0.11.3-cn -VersionLabel v0.11.3 -Publish -Draft
  ./scripts/release.ps1 -BuildRef release/v0.11.2-cn -UpstreamRef v0.11.2 -ReleaseTag v0.11.2-cn -VersionLabel v0.11.2 -Publish -Draft
  ./scripts/release.ps1 -BuildRef release/v0.11.1-cn -UpstreamRef v0.11.1 -ReleaseTag v0.11.1-cn -VersionLabel v0.11.1 -Publish -Draft
  ./scripts/release.ps1 -BuildRef release/v0.11.0-cn -UpstreamRef v0.11.0 -ReleaseTag v0.11.0-cn -VersionLabel v0.11.0 -Publish -Draft
  ```

---

### TODO 5：清理历史遗留 GitHub Releases
- [ ] 在 `continuous-cn` 与 `v0.11.0-cn`–`v0.11.4-cn` 全部验收上线后，评估并归档/删除旧版不规范的 `latest`（2026-06-29）与旧 `continuous`（2026-09-09）Release，避免玩家误下载过期构建。
