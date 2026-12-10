# GitHub 接入（SSH 方式）
#
# 前置条件：公钥已添加到 https://github.com/settings/ssh/new
# 用法：
#     .\scripts\github-connect.ps1                  # 只检测身份、配置 remote
#     .\scripts\github-connect.ps1 -Push            # 检测 + 配置 + 推送
#     .\scripts\github-connect.ps1 -RepoName foo -Push
#
# 说明：只使用 SSH，不依赖 github.com 的网页/OAuth 端点，
#       因此在当前网络环境下比 HTTPS 更可靠。

[CmdletBinding()]
param(
    [string]$RepoName = 'agent-lab',
    [string]$Owner    = '',
    [switch]$Push
)

$ErrorActionPreference = 'Continue'
# 注意：这里刻意用 Continue 而不是 Stop。
# Windows PowerShell 5.1 有一个坑：当原生命令（ssh/git）向 stderr 写内容时，
# 在 Stop 模式下会被当成"终止性错误"抛出，导致正常的认证失败信息把脚本打断。
# 因此下面所有外部命令都靠 $LASTEXITCODE 自己判断，不依赖异常机制。

$root   = Split-Path -Parent $PSScriptRoot
$sshExe = Join-Path $env:WINDIR 'System32\OpenSSH\ssh.exe'
$git    = Join-Path $root '.tools\git\cmd\git.exe'
$key    = Join-Path $root '.tools\ssh\id_ed25519'
$known  = Join-Path $root '.tools\ssh\known_hosts'

if (-not (Test-Path $key)) { throw "找不到 SSH 私钥：$key" }

$sshArgs = @(
    '-T', '-p', '22',
    '-i', $key,
    '-o', 'IdentitiesOnly=yes',
    '-o', "UserKnownHostsFile=$known",
    '-o', 'GlobalKnownHostsFile=NUL',
    '-o', 'StrictHostKeyChecking=accept-new',
    '-o', 'BatchMode=yes',
    '-o', 'ConnectTimeout=20',
    'git@github.com'
)

Write-Host '正在用 SSH 向 GitHub 验证身份…' -ForegroundColor Cyan
$output = ''
try {
    $output = (& $sshExe @sshArgs 2>&1 | Out-String)
} catch {
    $output = [string]$_.Exception.Message
}
$sshCode = $LASTEXITCODE
if ($output.Trim()) { Write-Host $output.Trim() }
Write-Host ("（ssh 退出码 $sshCode：0=成功，1=公钥尚未被 GitHub 接受）") -ForegroundColor DarkGray

$match = [regex]::Match($output, 'Hi\s+([A-Za-z0-9][A-Za-z0-9-]*)!')
if (-not $match.Success) {
    Write-Host ''
    Write-Host '尚未完成认证。请确认：' -ForegroundColor Yellow
    Write-Host '  1. 已把 .tools\ssh\id_ed25519_pub.txt 里的整行公钥加到 https://github.com/settings/ssh/new'
    Write-Host '  2. 添加后等了十几秒（GitHub 生效需要一点时间）'
    Write-Host '  3. 网络能连通 github.com:22 或 ssh.github.com:22'
    exit 1
}

$ghUser = $match.Groups[1].Value
if (-not $Owner) { $Owner = $ghUser }
Write-Host ''
Write-Host "认证成功，GitHub 账号：$ghUser" -ForegroundColor Green

$remoteUrl = "git@github.com:$Owner/$RepoName.git"
Write-Host "远程地址：$remoteUrl"

Push-Location $root
try {
    $existing = & $git remote 2>$null
    if ($existing -contains 'origin') {
        & $git remote set-url origin $remoteUrl
        Write-Host '已更新 origin' -ForegroundColor DarkGray
    } else {
        & $git remote add origin $remoteUrl
        Write-Host '已添加 origin' -ForegroundColor DarkGray
    }

    # 让本仓库固定使用工作区内的密钥与 known_hosts
    & $git config core.sshCommand ('"' + $sshExe + '" -i "' + $key + '" -o IdentitiesOnly=yes -o "UserKnownHostsFile=' + $known + '" -o StrictHostKeyChecking=accept-new')

    Write-Host "`n本地提交：" -ForegroundColor Cyan
    & $git log --oneline

    if ($Push) {
        Write-Host "`n正在推送 main…" -ForegroundColor Cyan
        & $git push -u origin main
        if ($LASTEXITCODE -ne 0) {
            Write-Host ''
            Write-Host '推送失败。最常见的原因是远程仓库还不存在：' -ForegroundColor Yellow
            Write-Host "  请先在 https://github.com/new 建一个空仓库（名字 $RepoName，不要勾 README/.gitignore/LICENSE）"
            exit 1
        }
        Write-Host "`n推送完成 ✅  https://github.com/$Owner/$RepoName" -ForegroundColor Green
    } else {
        Write-Host "`n已配置完成。执行推送： .\scripts\github-connect.ps1 -Push" -ForegroundColor Green
    }
}
finally {
    Pop-Location
}
