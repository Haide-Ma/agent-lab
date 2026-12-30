# 内网、外网与反向代理部署说明

> 适用版本：v0.3.1。本文只说明**当前实现**的访问边界与部署方式，不代表已经完成生产级安全加固。

## 1. 先说结论

- **本机**：启动器默认只绑定 `127.0.0.1`，无需口令；这是最推荐、最简单的用法。
- **内网共享**：绑定 `0.0.0.0` 或指定内网网卡，必须输入共享访问口令。HTTP 明文，只在受信任内网使用。
- **外网**：**不要把 8765 / 8766 直接映射到公网**。必须经公司 VPN / 零信任接入，或由 IT 使用 HTTPS 反向代理，并在外层做访问控制。应用内的共享口令只是第二道门，不能替代企业边界防护。
- 当前没有独立账号、SSO、MFA、权限细粒度、WAF、DDoS 防护、Windows 服务安装器或公网证书管理。这些属于生产化改造，不在 v0.3.1 范围。

## 2. 本机模式

启动器“仅本机（推荐）”：

- 监听 `127.0.0.1:8765`（可在启动器里改端口）；
- 不需要口令；浏览器只在本机可访问；
- 关闭启动器窗口即停止服务。

源码或控制台版对应命令：

```powershell
DesignPlatformServer.exe --headless --mode desktop --port 8765
```

## 3. 受信任内网共享

### 3.1 直接监听局域网

在启动器选择“内网共享（需口令）”，默认端口 8766。启动器显示类似：

```text
本机地址：http://127.0.0.1:8766
内网地址：http://192.168.1.20:8766
访问口令：XXXX-XXXX-XXXX-XXXX
```

同一网段的设备打开内网地址，进入登录页输入口令。控制台版等价命令：

```powershell
DesignPlatformServer.exe --headless --mode lan --port 8766
```

注意：

- 首次启动可能触发 Windows 防火墙提示。只允许专用网络；不要允许公用网络，除非 IT 明确评估并批准。
- 应用以当前 Windows 用户权限运行；数据在 `%LOCALAPPDATA%\DesignProductionPlatform\data`，口令在同级 `access-token.txt`。请保护这个用户目录。
- `--host 0.0.0.0` 会监听所有 IPv4 网卡。多网卡电脑（VPN、虚拟网卡）可能显示多个内网地址，请选择实际用于访问的网卡地址。
- 当前仅支持 IPv4 监听。如需 IPv6，请后续改造或由反向代理提供。

### 3.2 只监听回环，交给反向代理

应用只监听 `127.0.0.1:8766`，由同一台电脑上的反向代理终止 TLS：

```powershell
DesignPlatformServer.exe --headless --mode lan --host 127.0.0.1 --port 8766
```

这样外部只能访问反向代理的 443 端口，应用端口不直接暴露。反向代理需要配置有效证书、访问控制和审计；共享口令仍然保留，形成“企业边界 + 应用口令”两层。

### 3.3 作为本机常驻任务

当前没有安装 Windows 服务的脚本。IT 可以先用任务计划程序验证：

- 程序：`%LOCALAPPDATA%\Programs\DesignProductionPlatform\DesignPlatformServer.exe`
- 参数：`--headless --mode lan --host 127.0.0.1 --port 8766`
- 起始于：`%LOCALAPPDATA%\Programs\DesignProductionPlatform`
- 触发：系统启动时；
- 运行账户：专用低权限 Windows 用户；确保该用户的 `%LOCALAPPDATA%` 可写，并做好数据备份。

生产部署建议改用正式服务包装（例如企业已有的 NSSM/WinSW 方案），并补上日志轮转、进程守护、补丁与备份。使用任务计划程序时，请先验证服务账户下的 `%LOCALAPPDATA%` 路径和数据目录权限；本说明不替代公司 IT 的标准部署流程。

## 4. 外网：VPN 优先

最省风险的做法：

1. 在运行平台的电脑或内网服务器上启动内网共享模式；
2. 用户先连接公司 VPN 或零信任客户端；
3. 在 VPN 内打开平台的内网地址并输入访问口令；
4. 如条件允许，在 VPN 内也使用 HTTPS 反向代理，避免明文口令穿过共享办公网络。

不要把应用端口放到路由器端口映射、公网 NAT 或公开云主机安全组中。

## 5. HTTPS 反向代理示例

以下只是最小示例，需要 IT 按公司证书、域名、访问控制和日志规范调整。示例假设：

- 应用只监听 `127.0.0.1:8766`；
- 反向代理指向 `http://127.0.0.1:8766`；
- 反向代理把 `X-Forwarded-Proto` 设为 `https`。

### 5.1 Nginx

```nginx
server {
    listen 443 ssl http2;
    server_name platform.example.com;

    ssl_certificate     /etc/nginx/certs/platform.crt;
    ssl_certificate_key /etc/nginx/certs/platform.key;

    # 由企业 SSO / IP 白名单 / mTLS 提供外层访问控制，示例略
    client_max_body_size 2m;

    location / {
        proxy_pass http://127.0.0.1:8766;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 60s;
        proxy_send_timeout 60s;
    }
}
```

应用当前没有 WebSocket；不需要升级连接。如果外层使用 SSO 网关闭中继登录，请确保它不会把未经验证的用户头透传给应用，也不要依赖 `X-Forwarded-For` 做权限判断。

### 5.2 Caddy

```caddy
platform.example.com {
    tls /etc/caddy/certs/platform.crt /etc/caddy/certs/platform.key

    reverse_proxy 127.0.0.1:8766 {
        header_up X-Forwarded-Proto https
        header_up X-Forwarded-For {remote_host}
    }
}
```

Caddy 通常会自动设置转发头；上面的显式设置是为了确保应用收到 `X-Forwarded-Proto: https`。如果实际版本不支持该占位符，请以 Caddy 版本文档为准，或使用 Nginx 示例。

### 5.3 验证点

- 从公网只应能访问 443（或公司规定的入口），不能访问 8766；
- 访问 `https://platform.example.com` 应先跳转到登录页；
- 登录响应的 `Set-Cookie` 应包含 `Secure`、`HttpOnly`、`SameSite=Lax`；
- 未登录访问 `/api/projects` 必须返回 `401`，访问业务页面必须跳转到 `/login`；
- 退出登录后，旧的会话 Cookie 再访问业务 API 必须返回 `401`；
- 反向代理日志不记录口令或 Cookie；应用日志不记录请求体；
- 重启应用后旧会话失效属于当前设计，用户需重新输入口令。

## 6. 其他安全建议

1. **更换默认口令**：首次安装后由启动器生成；如曾复制或展示给他人，点击“更换口令”。不要把口令写进仓库、截图、工单或聊天记录。
2. **只在可信内网使用 HTTP**：共享口令和页面内容在 HTTP 下是明文。跨不可信网络必须使用 VPN 或 HTTPS。
3. **限制来源**：在防火墙、VPN 或反向代理外层限制访问来源；不要开放给整个互联网。
4. **最小权限运行**：使用专用低权限 Windows 账户运行服务；保护数据目录和口令文件的 Windows 权限。
5. **备份**：SQLite 使用 WAL；备份前最好停止服务，再复制整个数据目录；不要只复制 `.db` 文件而忽略 WAL/成果文件。当前没有自动备份。
6. **监控与日志**：应用日志在 `%LOCALAPPDATA%\DesignProductionPlatform\logs\launcher.log`（窗口版无控制台时）；控制台版直接输出。不要把应用日志当作企业审计系统的替代品。
7. **单实例**：启动器的可见窗口有单实例保护；控制台服务和启动器不要同时使用同一数据目录和同一端口。多实例共享 SQLite 不在当前支持范围内。
8. **演示身份**：访问口令通过后，页头仍能自由切换演示角色；这只用于模拟职责分离，不能当作真实多用户授权。真实生产化必须接入组织账号并由服务端派生身份。
9. **端口占用**：窗口启动器默认会尝试后续端口并提示；如果使用控制台/反向代理，请固定端口并显式检查占用。
10. **HTTPS 终止位置**：应用本身不终止 TLS；不要在应用前放置不提供证书验证的透明代理。

## 7. 明确未实现 / 不可声称

- 独立用户账号、密码策略、SSO、MFA、项目级 RBAC；
- 公网直接暴露加固、WAF、DDoS 清洗、IP 信誉；
- 应用内 TLS、证书自动续期；
- Windows 服务安装器、开机自启安装、自动备份恢复；
- 多实例高可用、负载均衡、集中审计与集中身份。

如果公司计划让外网用户长期使用，建议先由 IT 完成 VPN/零信任或 HTTPS 反向代理接入，再按生产化清单迭代身份、数据库、备份、监控与并发能力。
