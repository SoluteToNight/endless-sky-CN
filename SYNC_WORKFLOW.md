# Endless Sky CN 上游同步与本地回归

本页管源码同步和本地开发回归。正式包、版本 Tag、Remis 锁定快照和 GitHub Release 由 [RELEASE_SPEC.md](RELEASE_SPEC.md) 管理。

> **`scripts/sync-upstream.ps1` 和 `-Finish` 只同步及验证本地分支。** 编译时临时注入中文，结束后恢复源码。不安装、不叠加旧数据包，也不推送远端；正式构建及发布另走发布规范。

## 1. 分支与同步边界

- `master` 是上游镜像，只接受相对 `upstream/master` 的快进更新。
- `feature/cjk-localization` 是桌面汉化主线。rebase 会重写本地提交；工作树有改动、存在旧注入或本地与远端分叉时，先处理这些情况，不自动 stash、覆盖或强推。
- Android 另有独立主线和锁定基线，不跟着桌面上游同步自动重打包。正式稳定版使用附注 Tag，滚动版和历史修订命名见发布规范。

## 2. 本地同步

在 PowerShell 7 的仓库根目录运行。先确认位于 `feature/cjk-localization`，已跟踪改动已处理，没有未完成的 rebase 或 `scripts/.injected_state.json`。正常更新只需：

```powershell
./scripts/sync-upstream.ps1
```

脚本拉取两个远端，核对分叉，快进本地 `master`，再将汉化分支 rebase 到本次目标。若远端汉化分支有本地未包含的提交，先用 `git log --left-right --oneline feature/cjk-localization...origin/feature/cjk-localization` 核对，处理后重新运行上面的命令。不要强推或绕过检查。

只有脚本已留下同步状态时才续跑：

- **rebase 冲突**：按语义解决，`git add` 对应文件并执行 `git rebase --continue`，重复至结束。不要整文件套用 ours/theirs。
- **基线未对齐**：核对上游改动、UI 键、译文及注入映射，再更新并提交 `localization/baseline.json` 和相关文件。`upstream_ref` 为 `continuous`，`upstream_commit` 为脚本给出的完整目标 SHA；变更输入的 SHA-256 按 Git blob 内容计算。不要只改版本号来跳过审查。
- **编译失败**：先确认注入已还原，修复后保持工作树干净。若本地 `master` 在中途移动，先核实目标，不要直接删除状态。

```powershell
./scripts/sync-upstream.ps1 -Finish
```

续跑不再拉取或 rebase。首次和续跑均在构建前核对目标是否已进入当前分支、已提交的版本锁及输入哈希；失败不自动改锁，保留状态供重试。只有全部验证成功才清除状态。

## 3. 本地回归

- 先运行 `python scripts/inject_hardcoded.py --check` 核对映射；显示只翻译展示层，保留查找键和存档键。核对 UTF-8 字符边界、CJK 断行、字形着色器、字体回退和纹理图集。
- 使用仓库 MinGW 配置在本地构建环境中做编译和运行回归。需要注入译文时用隔离工作树，编译失败也须确认注入已还原；不能在源码差异里留下临时中文注入。
- 同步脚本核对基线后严格注入并编译，不更新 `install/mingw/`，也不碰缓存的旧滚动数据包。同步成功不代表构建了可分发版本。
- 正式验证从发布规范选定 Tag / SHA / Remis 快照重新出独立产物，检查清单和 SHA-256，再试实际包。同步不上传 GitHub Release，也不替代版本发布。

## 4. 提交前核对

- 按功能提交，中文硬编码映射在 `localization/hardcoded_zh.json`；UI 资源在 `localization/zh_ui/`。本地状态、缓存、临时覆盖和输出包不纳入提交。
- 代码回归至少检查字体回退、中英混排、CJK 断行和新 UI 悬浮说明。记录一份上游变更和冲突摘要，明确本地验证与远端推送是否分别完成。
