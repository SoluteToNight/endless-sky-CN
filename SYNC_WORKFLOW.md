# Endless Sky CN 上游同步与本地回归

本页管源码同步和本地开发回归。正式包、版本 Tag、Remis 锁定快照和 GitHub Release 由 [RELEASE_SPEC.md](RELEASE_SPEC.md) 管理。

> **`scripts/sync-upstream.ps1` 和 `-Finish` 只同步及验证本地分支。** 编译时临时注入中文，结束后恢复源码。不安装、不叠加旧数据包，也不推送远端；正式构建及发布另走发布规范。

## 1. 分支与同步边界

- `master` 是上游镜像，只接受相对 `upstream/master` 的快进更新。
- `feature/cjk-localization` 是桌面汉化主线。rebase 会重写本地提交；工作树有改动、存在旧注入或本地与远端分叉时，先处理这些情况，不自动 stash、覆盖或强推。
- Android 另有独立主线和锁定基线，不跟着桌面上游同步自动重打包。正式稳定版使用附注 Tag，滚动版和历史修订命名见发布规范。

## 2. 本地同步

先确认当前分支、已跟踪改动、rebase 状态及 `scripts/.injected_state.json`；发现注入状态先检查，不要带着注入文件 rebase 或提交。下载上游引用后先看本地与远端汉化分支是否分叉：

```powershell
git status --short --branch
git fetch upstream --tags
git fetch origin
git log --left-right --oneline feature/cjk-localization...origin/feature/cjk-localization
```

仅当工作树无待保留的已跟踪改动、远端汉化提交已核对且需要同步时，再执行：

```powershell
git switch master
git merge --ff-only upstream/master
git switch feature/cjk-localization
git rebase master
```

每一步成功后再继续。上游修改接口时按语义适配，不整文件套用 ours/theirs；若删除汉化依赖或发生无法判断的冲突，停在 rebase 现场。处理后使用 `git rebase --continue`；手动执行以上全部步骤不需要 `-Finish`；若是脚本因冲突退出且留下同步状态，则在完成 rebase 后运行 `./scripts/sync-upstream.ps1 -Finish`，仅完成本地验证。

## 3. 本地回归

- 先运行 `python scripts/inject_hardcoded.py --check` 核对映射；显示只翻译展示层，保留查找键和存档键。核对 UTF-8 字符边界、CJK 断行、字形着色器、字体回退和纹理图集。
- 使用仓库 MinGW 配置在本地构建环境中做编译和运行回归。需要注入译文时用隔离工作树，编译失败也须确认注入已还原；不能在源码差异里留下临时中文注入。
- 同步脚本仅用严格注入后编译来检查改动，不更新 `install/mingw/`，也不碰缓存的旧滚动数据包。同步成功不代表构建了可分发版本。
- 正式验证从发布规范选定 Tag / SHA / Remis 快照重新出独立产物，检查清单和 SHA-256，再试实际包。同步不上传 GitHub Release，也不替代版本发布。

## 4. 提交前核对

- 按功能提交，中文硬编码映射在 `localization/hardcoded_zh.json`；UI 资源在 `localization/zh_ui/`。本地状态、缓存、临时覆盖和输出包不纳入提交。
- 代码回归至少检查字体回退、中英混排、CJK 断行和新 UI 悬浮说明。记录一份上游变更和冲突摘要，明确本地验证与远端推送是否分别完成。
