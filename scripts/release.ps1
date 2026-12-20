param(
	[string]$BuildRef = "",
	[string]$UpstreamRef = "",

	[Parameter(Mandatory = $true)]
	[string]$ReleaseTag,

	[Parameter(Mandatory = $true)]
	[string]$VersionLabel,

	[string]$RemisUrl = "http://127.0.0.1:1453",
	[string]$ProjectId = "e7251e11-329f-4c64-9708-2f7b0fb3a0a3",
	[string]$SnapshotId = "",
	[string]$OutputRoot = "",
	[string]$Mapping = "",
	[string]$ZhUiDir = "",
	[string]$AndroidRepo = "",
	[string]$AndroidCommit = "",
	[switch]$StrictHardcoded,
	[switch]$SkipBuild,
	[switch]$SkipWinmmZip,
	[switch]$IncludePlugin,
	[switch]$SkipInstaller,
	[switch]$KeepWorktree,
	[switch]$Publish,
	[switch]$Prerelease,
	[switch]$Draft
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$repoRoot = Split-Path -Parent $PSScriptRoot
$ucrtBin = "D:\DevEnvs\msys64\ucrt64\bin"

if (-not $SkipBuild) {
	if (-not (Test-Path -LiteralPath (Join-Path $ucrtBin "x86_64-w64-mingw32-g++.exe"))) {
		throw "找不到 MSYS2 ucrt64 工具链: $ucrtBin"
	}
	if (-not $SkipInstaller -and -not (Test-Path -LiteralPath (Join-Path $ucrtBin "makensis.exe"))) {
		throw "找不到 makensis.exe；请先安装 NSIS: D:\DevEnvs\msys64\usr\bin\pacman.exe -S --noconfirm mingw-w64-ucrt-x86_64-nsis"
	}
	$env:PATH = "$ucrtBin;$env:PATH"
}

function Resolve-Python {
	$candidates = @(
		"D:\DevEnvs\miniconda3\python.exe",
		"python",
		"python3",
		"py"
	)
	foreach ($candidate in $candidates) {
		if (Test-Path -LiteralPath $candidate) {
			$path = $candidate
		} else {
			$resolved = Get-Command $candidate -ErrorAction SilentlyContinue
			if (-not $resolved) { continue }
			$path = $resolved.Source
		}
		& $path -c "import sys" 2>$null
		if ($LASTEXITCODE -eq 0) { return $path }
	}
	throw "找不到可用的 Python 解释器。"
}

$pythonPath = Resolve-Python
$pyArgs = @(
	(Join-Path $PSScriptRoot "build_release.py"),
	"--release-tag", $ReleaseTag,
	"--version-label", $VersionLabel,
	"--remis-url", $RemisUrl,
	"--project-id", $ProjectId
)
if ($BuildRef) { $pyArgs += @("--build-ref", $BuildRef) }
if ($UpstreamRef) { $pyArgs += @("--upstream-ref", $UpstreamRef) }
if ($Mapping) { $pyArgs += @("--mapping", $Mapping) }
if ($SnapshotId) { $pyArgs += @("--snapshot-id", $SnapshotId) }
if ($OutputRoot) { $pyArgs += @("--output-root", $OutputRoot) }
if ($ZhUiDir) { $pyArgs += @("--zh-ui-dir", $ZhUiDir) }
if ($StrictHardcoded) { $pyArgs += "--strict-hardcoded" }
if ($SkipBuild) { $pyArgs += "--skip-build" }
if ($SkipWinmmZip) { $pyArgs += "--skip-winmm-zip" }
if ($IncludePlugin) { $pyArgs += "--include-plugin" }
if ($SkipInstaller) { $pyArgs += "--skip-installer" }
if ($AndroidRepo) { $pyArgs += @("--android-repo", $AndroidRepo) }
if ($AndroidCommit) { $pyArgs += @("--android-commit", $AndroidCommit) }
if ($KeepWorktree) { $pyArgs += "--keep-worktree" }
if ($Publish) { $pyArgs += "--publish" }
if ($Prerelease) { $pyArgs += "--prerelease" }
if ($Draft) { $pyArgs += "--draft" }

$windowsSsh = Join-Path $env:WINDIR "System32\OpenSSH\ssh.exe"
if (Test-Path -LiteralPath $windowsSsh) {
	$env:GIT_SSH_COMMAND = $windowsSsh.Replace("\", "/")
}

& $pythonPath @pyArgs
if ($LASTEXITCODE -ne 0) {
	throw "发布流水线执行失败，退出码: $LASTEXITCODE"
}
