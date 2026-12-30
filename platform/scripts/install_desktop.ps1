param(
  [string]$SourceDir = "",
  [string]$InstallDir = "",
  [string]$DesktopDir = "",
  [string]$ShortcutName = "设计生产智能体平台"
)

$ErrorActionPreference = "Stop"
$PlatformDir = Split-Path -Parent $PSScriptRoot
if (-not $SourceDir) {
  $SourceDir = Join-Path $PlatformDir "release\DesignPlatform"
}
$SourceDir = (Resolve-Path -LiteralPath $SourceDir).Path
$sourceExe = Join-Path $SourceDir "DesignPlatform.exe"
if (-not (Test-Path -LiteralPath $sourceExe)) {
  throw "未找到打包产物。请先运行 scripts\build_exe.ps1。"
}
if (-not $InstallDir) {
  if (-not $env:LOCALAPPDATA) {
    throw "未找到 LOCALAPPDATA，无法确定当前用户的安装位置。"
  }
  $InstallDir = Join-Path $env:LOCALAPPDATA "Programs\DesignProductionPlatform"
}
if (-not $DesktopDir) {
  $DesktopDir = [Environment]::GetFolderPath("Desktop")
}
if (-not (Test-Path -LiteralPath $DesktopDir)) {
  throw "未找到桌面目录：$DesktopDir"
}

$running = Get-Process -Name "DesignPlatform" -ErrorAction SilentlyContinue
if ($running) {
  throw "设计生产智能体平台正在运行。请关闭启动器窗口后再安装新版本。"
}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Copy-Item -Path (Join-Path $SourceDir "*") -Destination $InstallDir -Recurse -Force
$exePath = Join-Path $InstallDir "DesignPlatform.exe"
if (-not (Test-Path -LiteralPath $exePath)) {
  throw "安装后未找到：$exePath"
}

$version = "unknown"
foreach ($versionFile in @(
  (Join-Path $InstallDir "VERSION"),
  (Join-Path $SourceDir "VERSION")
)) {
  if (Test-Path -LiteralPath $versionFile) {
    $version = (Get-Content -LiteralPath $versionFile -Raw -Encoding UTF8).Trim()
    break
  }
}

$shell = New-Object -ComObject WScript.Shell
$shortcutPath = Join-Path $DesktopDir ($ShortcutName + ".lnk")
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $exePath
$shortcut.WorkingDirectory = $InstallDir
$shortcut.IconLocation = "$exePath,0"
$shortcut.Description = "设计生产智能体平台 V$version - 桌面启动器"
$shortcut.WindowStyle = 1
$shortcut.Save()

if (-not (Test-Path -LiteralPath $shortcutPath)) {
  throw "桌面快捷方式未创建：$shortcutPath"
}
Write-Host "安装完成 ✅"
Write-Host "EXE：$exePath"
Write-Host "桌面快捷方式：$shortcutPath"
Write-Host "快捷方式目标：$exePath"
Write-Host "数据目录（首次启动后生成）：$env:LOCALAPPDATA\DesignProductionPlatform\data"
