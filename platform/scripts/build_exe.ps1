param(
  [string]$PlatformDir = ""
)

$ErrorActionPreference = "Continue"
if (-not $PlatformDir) {
  $PlatformDir = Split-Path -Parent $PSScriptRoot
}
$PlatformDir = (Resolve-Path -LiteralPath $PlatformDir).Path
$WorkspaceDir = Split-Path -Parent $PlatformDir
$Version = (Get-Content -LiteralPath (Join-Path $PlatformDir "VERSION") -Raw -Encoding UTF8).Trim()

$Uv = Join-Path $WorkspaceDir ".tools\uv\uv.exe"
if (-not (Test-Path -LiteralPath $Uv)) {
  $foundUv = Get-Command uv.exe -ErrorAction SilentlyContinue
  if (-not $foundUv) {
    throw "未找到 uv。请保留工作区的 .tools\uv\uv.exe，或把 uv 加入 PATH。"
  }
  $Uv = $foundUv.Source
}
$BasePython = Join-Path $WorkspaceDir ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $BasePython)) {
  $foundPython = Get-Command python.exe -ErrorAction SilentlyContinue
  if (-not $foundPython) {
    throw "未找到 Python 3.11+。"
  }
  $BasePython = $foundPython.Source
}

$BuildVenv = Join-Path $WorkspaceDir ".tmp\pyinstaller-venv"
$BuildPython = Join-Path $BuildVenv "Scripts\python.exe"
$env:UV_CACHE_DIR = Join-Path $WorkspaceDir ".tmp\uv-cache"
New-Item -ItemType Directory -Force -Path $env:UV_CACHE_DIR | Out-Null

if (-not (Test-Path -LiteralPath $BuildPython)) {
  Write-Host "创建打包用临时虚拟环境：$BuildVenv"
  & $Uv venv $BuildVenv --python $BasePython --quiet
  if ($LASTEXITCODE -ne 0) {
    throw "创建打包虚拟环境失败。"
  }
}

$pyiInstalled = Test-Path -LiteralPath (Join-Path $BuildVenv "Lib\site-packages\PyInstaller\__init__.py")
if (-not $pyiInstalled) {
  Write-Host "首次构建需要下载 PyInstaller（只安装到 .tmp\pyinstaller-venv，不修改项目 .venv）。"
  & $Uv pip install --python $BuildPython --quiet "pyinstaller>=6.11"
  if ($LASTEXITCODE -ne 0) {
    throw "安装 PyInstaller 失败。请检查网络或配置可用的包镜像后重试。"
  }
}

$BuildRoot = Join-Path $PlatformDir "build"
$WorkDir = Join-Path $BuildRoot "pyinstaller"
$DistDir = Join-Path $BuildRoot "dist"
$ReleaseDir = Join-Path $PlatformDir "release\DesignPlatform"
New-Item -ItemType Directory -Force -Path $WorkDir, $DistDir, $ReleaseDir | Out-Null

$parts = @($Version.Split(".") | ForEach-Object { [int]$_ })
while ($parts.Count -lt 4) { $parts += 0 }
$tuple = "($($parts[0]),$($parts[1]),$($parts[2]),$($parts[3]))"

$builds = @(
  @{
    Key = "windowed"
    Name = "DesignPlatform"
    Mode = "--windowed"
    Description = "设计生产智能体平台 桌面启动器"
  },
  @{
    Key = "server"
    Name = "DesignPlatformServer"
    Mode = "--console"
    Description = "设计生产智能体平台 内网服务"
  }
)

foreach ($build in $builds) {
  $name = $build.Name
  $versionFile = Join-Path $WorkDir ("version_" + $build.Key + ".txt")
  $versionText = @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=$tuple, prodvers=$tuple, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0,0)),
  kids=[
    StringFileInfo([StringTable('080404b0', [
      StringStruct('CompanyName', '设计生产智能体平台'),
      StringStruct('FileDescription', '$($build.Description)'),
      StringStruct('FileVersion', '$Version'),
      StringStruct('InternalName', '$name'),
      StringStruct('OriginalFilename', '$name.exe'),
      StringStruct('ProductName', '设计生产智能体平台'),
      StringStruct('ProductVersion', '$Version')
    ])]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
"@
  [System.IO.File]::WriteAllText($versionFile, $versionText, [System.Text.UTF8Encoding]::new($false))

  $pyiArgs = @(
    "-m", "PyInstaller",
    "--noconfirm", "--clean", "--onefile", $build.Mode,
    "--name", $name,
    "--icon", (Join-Path $PlatformDir "assets\platform.ico"),
    "--version-file", $versionFile,
    "--paths", $PlatformDir,
    "--hidden-import", "platform_app.gui",
    "--add-data", "$(Join-Path $PlatformDir 'web');web",
    "--add-data", "$(Join-Path $PlatformDir 'VERSION');.",
    "--add-data", "$(Join-Path $PlatformDir 'assets');assets",
    "--distpath", $DistDir,
    "--workpath", (Join-Path $BuildRoot ("work-" + $build.Key)),
    "--specpath", (Join-Path $WorkDir $build.Key),
    (Join-Path $PlatformDir "desktop.py")
  )

  Write-Host "构建 $name.exe（V$Version，$($build.Key)）..."
  Push-Location $PlatformDir
  try {
    & $BuildPython @pyiArgs
    if ($LASTEXITCODE -ne 0) {
      throw "PyInstaller 构建失败：$name"
    }
  } finally {
    Pop-Location
  }

  $built = Join-Path $DistDir "$name.exe"
  if (-not (Test-Path -LiteralPath $built)) {
    throw "未找到构建产物：$built"
  }
  Copy-Item -LiteralPath $built -Destination $ReleaseDir -Force
}

Copy-Item -LiteralPath (Join-Path $PlatformDir "VERSION") -Destination $ReleaseDir -Force
Copy-Item -LiteralPath (Join-Path $PlatformDir "README.md") -Destination $ReleaseDir -Force
$docsSource = Join-Path $PlatformDir "docs"
$docsTarget = Join-Path $ReleaseDir "docs"
if (Test-Path -LiteralPath $docsTarget) {
  Remove-Item -LiteralPath $docsTarget -Recurse -Force
}
Copy-Item -LiteralPath $docsSource -Destination $docsTarget -Recurse -Force

Write-Host "构建完成 ✅"
foreach ($name in @("DesignPlatform.exe", "DesignPlatformServer.exe")) {
  $info = Get-Item -LiteralPath (Join-Path $ReleaseDir $name)
  Write-Host "EXE：$($info.FullName)"
  Write-Host "大小：$([math]::Round($info.Length / 1MB, 2)) MB"
}
Write-Host "下一步运行：powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_desktop.ps1"
