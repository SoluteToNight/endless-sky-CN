param(
	[switch]$Finish
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = Split-Path -Parent $PSScriptRoot
$featureBranch = "feature/cjk-localization"
$originalLocation = Get-Location
$injectionActive = $false

function Assert-LastExitCode {
	param([string]$Action)
	if ($LASTEXITCODE -ne 0) {
		throw "$Action 失败，退出码: $LASTEXITCODE"
	}
}

function Get-GitPath {
	param([string]$Name)
	$path = & git rev-parse --git-path $Name
	Assert-LastExitCode "解析 Git 路径 $Name"
	return $path
}

function Assert-NoRebase {
	if ((Test-Path -LiteralPath (Get-GitPath "rebase-merge")) `
		-or (Test-Path -LiteralPath (Get-GitPath "rebase-apply"))) {
		throw "检测到未完成的 rebase。请由 Agent 解决冲突并执行 git rebase --continue。"
	}
}

function Assert-CleanTrackedTree {
	& git diff --quiet
	$worktreeStatus = $LASTEXITCODE
	& git diff --cached --quiet
	$indexStatus = $LASTEXITCODE
	if ($worktreeStatus -ne 0 -or $indexStatus -ne 0) {
		& git status --short
		throw "已跟踪文件存在修改。请由 Agent 判断、提交或恢复后再同步。"
	}

	$untracked = @(& git ls-files --others --exclude-standard)
	Assert-LastExitCode "检查未跟踪文件"
	if ($untracked.Count -gt 0) {
		Write-Warning "保留以下未跟踪文件；如与目标分支冲突，git switch 会安全停止:"
		$untracked | ForEach-Object { Write-Warning "  $_" }
	}
}

function Resolve-Python {
	# The Microsoft Store "python" alias on PATH exits with 9009 when no
	# interpreter is installed behind it, so a candidate is only accepted once
	# it has actually run. The known-good interpreter is tried first to avoid
	# poking the broken alias at all.
	$candidates = @(
		"D:\DevEnvs\miniconda3\python.exe",
		"python",
		"python3",
		"py"
	)
	foreach($candidate in $candidates)
	{
		if(Test-Path -LiteralPath $candidate)
		{
			$path = $candidate
		}
		else
		{
			$resolved = Get-Command $candidate -ErrorAction SilentlyContinue
			if(-not $resolved)
			{
				continue
			}
			$path = $resolved.Source
		}
		& $path -c "import sys" 2>$null
		if($LASTEXITCODE -eq 0)
		{
			return $path
		}
	}
	throw "找不到可用的 Python 解释器；请安装 Python 或修改 Resolve-Python 中的候选路径。"
}

function Invoke-BuildValidation {
	$script:injectionActive = $true
	$restoreFailed = $false
	try {
		& $script:pythonPath scripts/inject_hardcoded.py --strict
		Assert-LastExitCode "注入中文"
		& cmake --build build/mingw --config Release
		Assert-LastExitCode "构建验证"
	}
	finally {
		if ($script:injectionActive) {
			& $script:pythonPath scripts/inject_hardcoded.py --restore
			$restoreFailed = $LASTEXITCODE -ne 0
			$script:injectionActive = $false
		}
	}
	if ($restoreFailed) {
		throw "自动恢复失败，注入状态已保留，必须由 Agent 处理。"
	}
}

function Assert-SyncBaseline {
	param([string]$Target)

	& git merge-base --is-ancestor $Target HEAD
	Assert-LastExitCode "确认当前分支已包含同步目标 $Target"
	# Read the committed lock and reuse the release checks without contacting Remis.
	$check = @'
import json, sys
sys.path.insert(0, 'scripts')
from build_release import read_git_file, verify_localization_inputs
try:
    lock = json.loads(read_git_file('HEAD', 'localization/baseline.json'))
    current = lock.get('upstream_commit')
    if lock.get('upstream_ref') != 'continuous' or current != sys.argv[1]:
        sys.exit(f'当前基线: {lock.get("upstream_ref")} / {current}')
    verify_localization_inputs('HEAD', lock)
except (ValueError, AttributeError, KeyError, TypeError) as error:
    sys.exit(f'基线文件无效: {error}')
'@
	& $script:pythonPath -B -c $check $Target
	if ($LASTEXITCODE -ne 0) {
		throw "基线校验失败。期望 continuous / $Target。请核对并提交 localization/baseline.json 和相关译文，再运行 ./scripts/sync-upstream.ps1 -Finish。"
	}
}

function Finish-Sync {
	param([string]$StateFile)

	if (-not (Test-Path -LiteralPath $StateFile)) {
		throw "缺少同步状态，不能安全执行验证。"
	}
	Assert-NoRebase
	Assert-CleanTrackedTree
	if ((& git branch --show-current) -ne $featureBranch) {
		throw "验证必须在 $featureBranch 分支执行。"
	}

	$syncState = @(Get-Content -LiteralPath $StateFile)
	if ($syncState.Count -notin 2, 3) {
		throw "同步状态格式无效，请由 Agent 检查。"
	}
	$oldMaster = $syncState[0]
	$target = & git rev-parse --verify refs/heads/master
	Assert-LastExitCode "读取本地 master"
	# Older two-line states did not record the target; use the fast-forwarded master.
	if ($syncState.Count -eq 3 -and $syncState[2] -cne $target) {
		throw "本地 master 已变化（当前 $target，期望 $($syncState[2])），请核对本次同步目标。"
	}
	Assert-SyncBaseline $target

	Write-Host "构建验证汉化分支..." -ForegroundColor Yellow
	Invoke-BuildValidation
	Assert-CleanTrackedTree

	Remove-Item -LiteralPath $StateFile
	Write-Host "=== 本地编译验证完成，未安装、未推送 ===" -ForegroundColor Green
	Write-Host "上游更新摘要:"
	& git log --oneline "$oldMaster..master"
	Assert-LastExitCode "生成上游更新摘要"
}

try {
	Set-Location $repoRoot
	$stateFile = Get-GitPath "sync-upstream-state"
	$windowsSsh = Join-Path $env:WINDIR "System32\OpenSSH\ssh.exe"
	if (-not (Test-Path -LiteralPath $windowsSsh)) {
		throw "找不到 Windows OpenSSH: $windowsSsh"
	}
	$env:GIT_SSH_COMMAND = $windowsSsh.Replace("\", "/")
	# vcpkg's MinGW toolchain locates the compiler via find_program() on
	# "x86_64-w64-mingw32-gcc", so the prefixed variant has to be reachable.
	$ucrtBin = "D:\DevEnvs\msys64\ucrt64\bin"
	if (-not (Test-Path -LiteralPath (Join-Path $ucrtBin "x86_64-w64-mingw32-g++.exe"))) {
		throw "找不到 MSYS2 ucrt64 工具链: $ucrtBin"
	}
	$env:PATH = "$ucrtBin;$env:PATH"
	$script:pythonPath = Resolve-Python
	Write-Host "Python 解释器: $script:pythonPath" -ForegroundColor DarkGray

	if ($Finish) {
		Finish-Sync $stateFile
		exit 0
	}

	Write-Host "=== 同步上游 endless-sky ===" -ForegroundColor Cyan
	Assert-NoRebase
	Assert-CleanTrackedTree
	if (Test-Path -LiteralPath $stateFile) {
		throw "存在未完成的同步状态，请由 Agent 检查后执行 scripts/sync-upstream.ps1 -Finish。"
	}
	if ((& git branch --show-current) -ne $featureBranch) {
		throw "请从 $featureBranch 分支启动同步。"
	}

	& git remote get-url upstream *> $null
	Assert-LastExitCode "检查 upstream 远端"
	& git remote get-url origin *> $null
	Assert-LastExitCode "检查 origin 远端"

	Write-Host "获取 upstream 和 origin..." -ForegroundColor Yellow
	& git fetch upstream --tags --force
	Assert-LastExitCode "获取 upstream"
	& git fetch origin
	Assert-LastExitCode "获取 origin"

	$oldMaster = & git rev-parse master
	Assert-LastExitCode "读取 master"
	$expectedFeature = & git rev-parse "refs/remotes/origin/$featureBranch"
	Assert-LastExitCode "读取 origin 汉化分支"
	$behindOrigin = [int](& git rev-list --count "$featureBranch..refs/remotes/origin/$featureBranch")
	Assert-LastExitCode "检查汉化分支远端差异"
	if ($behindOrigin -ne 0) {
		throw "$featureBranch 落后于 origin；请由 Agent 先整合远端提交。"
	}
	$target = & git rev-parse --verify refs/remotes/upstream/master
	Assert-LastExitCode "读取上游同步目标"
	& git merge-base --is-ancestor $oldMaster $target
	Assert-LastExitCode "确认本地 master 可快进至 $target"
	Set-Content -LiteralPath $stateFile -Value @($oldMaster, $expectedFeature, $target) -Encoding utf8NoBOM

	Write-Host "更新本地 master..." -ForegroundColor Yellow
	& git switch master
	Assert-LastExitCode "切换 master"
	& git merge --ff-only $target
	Assert-LastExitCode "快进 master"

	Write-Host "Rebase $featureBranch..." -ForegroundColor Yellow
	& git switch $featureBranch
	Assert-LastExitCode "切换汉化分支"
	& git rebase master
	if ($LASTEXITCODE -ne 0) {
		Write-Host "检测到冲突。无冲突提交已自动处理，当前 rebase 状态保持不变。" -ForegroundColor Red
		Write-Host "请由 Agent 解决冲突并循环执行 git rebase --continue；完成后运行:"
		Write-Host "  scripts/sync-upstream.ps1 -Finish"
		exit 2
	}

	Finish-Sync $stateFile
}
finally {
	Set-Location $originalLocation
}
