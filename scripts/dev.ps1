# 开发环境引导脚本（PowerShell）
#
# 用法（注意前面的点，表示在当前会话里生效）：
#     . .\scripts\dev.ps1
#
# 它做三件事：
#   1. 把便携版 git / gh / uv 和项目虚拟环境的 Scripts 加进 PATH；
#   2. 设置 PYTHONPATH，让 src/agent 可以直接 import；
#   3. 打开 UTF-8 输出，避免中文在 Windows 控制台变成乱码。

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $root 'pyproject.toml'))) {
    throw "找不到项目根目录：$root"
}

# 1) PATH：便携工具链 + 虚拟环境
$toolPaths = @(
    (Join-Path $root '.tools\git\cmd'),
    (Join-Path $root '.tools\gh\bin'),
    (Join-Path $root '.tools\uv'),
    (Join-Path $root '.venv\Scripts')
)
foreach ($p in $toolPaths) {
    if ((Test-Path $p) -and ($env:PATH -notlike "*$p*")) {
        $env:PATH = "$p;$env:PATH"
    }
}

# 2) Python 相关
$env:PYTHONPATH   = Join-Path $root 'src'
$env:PYTHONUTF8   = '1'      # 让 print 直接输出 UTF-8，中文不再乱码
$env:PYTHONIOENCODING = 'utf-8'

# 3) 工具链缓存都留在工作区内，不污染用户目录
$env:UV_CACHE_DIR          = Join-Path $root '.tools\uv-cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $root '.tools\python'
$env:GH_CONFIG_DIR         = Join-Path $root '.tools\gh-config'
$env:GH_PAGER              = 'cat'
$env:NO_COLOR              = '1'

Write-Host ''
Write-Host '智能体开发环境已就绪' -ForegroundColor Green
Write-Host "  项目根目录 : $root"
Write-Host "  Python     : $(& (Join-Path $root '.venv\Scripts\python.exe') -V 2>&1)"
Write-Host "  git        : $(& (Join-Path $root '.tools\git\cmd\git.exe') --version 2>&1)"
Write-Host "  gh         : $(& (Join-Path $root '.tools\gh\bin\gh.exe') --version 2>&1)"
Write-Host ''
Write-Host '常用命令：' -ForegroundColor Cyan
Write-Host '  pytest -q                        # 跑测试'
Write-Host '  ruff check src tests             # 代码检查'
Write-Host '  python -m agent.main --check     # 离线自检'
Write-Host '  python -m agent.main "你的问题"   # 单轮对话'
Write-Host '  python -m agent.main -i          # 多轮对话'
Write-Host ''
