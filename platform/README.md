# 设计生产智能体平台 · V0.3.1 桌面 / 内网版

> **当前唯一实现版本：v0.3.1**（2026-12-30）。
> 这是 V0.3 框架的可运行版本：把“施工图完整 → 工程算量 → 造价 → 文本 → 成果打包”的总调度主线、人工闸门、效果图分支和版本失效做成了可操作的工作台，并增加 Windows 桌面启动器、内网共享口令登录和独立 EXE。
> **重要：本版所有专业成果由离线演示适配器生成，只用于验证流程，不是正式施工图、算量、造价或实施方案。**

![工作台 G-DWG 审核界面（v0.3.1，内网登录后）](docs/screenshots/dgwg-review.png)

## 1. 直接开始（推荐桌面快捷方式）

桌面上已创建快捷方式 **“设计生产智能体平台”**。双击后：

1. 桌面启动器自动以 **仅本机模式** 启动服务（默认 `http://127.0.0.1:8765`）；
2. 自动打开默认浏览器进入工作台；
3. 关闭启动器窗口时，本次启动的本机服务一并停止。

启动器里也可以：

- 在“运行方式”切换 **仅本机（推荐）** / **内网共享（需口令）**；
- 启动、停止服务，打开或复制本机地址；
- 查看和复制内网地址、访问口令，或更换口令；
- 打开数据目录，查看演示数据和外网访问边界提示。

如果快捷方式不在当前桌面，可直接运行发布目录的 `DesignPlatform.exe`，或在 `platform/` 下执行安装脚本重新生成快捷方式（见第 7 节）。

默认位置：

| 内容 | 路径 |
|---|---|
| 已安装的程序 | `%LOCALAPPDATA%\Programs\DesignProductionPlatform\DesignPlatform.exe` |
| 项目内发布副本 | `platform\release\DesignPlatform\DesignPlatform.exe` |
| 数据目录（首次启动后生成） | `%LOCALAPPDATA%\DesignProductionPlatform\data` |
| 访问口令文件 | `%LOCALAPPDATA%\DesignProductionPlatform\access-token.txt` |
| 启动器日志 | `%LOCALAPPDATA%\DesignProductionPlatform\logs\launcher.log` |

> 单文件 EXE 首次启动需要先把运行库解包到 Windows 临时目录，可能等待几秒。当前 EXE 没有购买代码签名证书，个别电脑可能出现 SmartScreen 提示；企业分发前请联系 IT 决定签名与分发策略。

## 2. 本版新增了什么

- **Windows 单文件 EXE**：窗口版 `DesignPlatform.exe` 用于桌面启动器；同时提供控制台服务版 `DesignPlatformServer.exe`，便于 IT 以 `--headless` 方式运行或由反向代理托管。
- **桌面启动器**：本机/内网模式、端口、状态、访问地址、访问口令、数据目录、打开工作台/数据目录；端口被占用时界面模式自动尝试后续端口并提示。
- **内网共享访问控制**：强制访问口令登录；登录成功后签发 `HttpOnly`、`SameSite=Lax` 的签名会话 Cookie；会话 8 小时有效；退出登录、更换口令或重启服务后旧会话失效。
- **口令管理**：首次启动生成 16 位分组口令并保存到当前 Windows 用户目录；可在启动器更换。连续输错 8 次后进入 60 秒限流。
- **外网边界**：本版不提供公网暴露开关。外网必须经公司 VPN，或由 IT 管理的 HTTPS 反向代理并配置访问控制；HTTP 仅用于受信任内网。
- **冻结资源适配**：PyInstaller 运行时，网页、版本号、图标和 `VERSION` 从解包资源目录读取；用户数据写到 `%LOCALAPPDATA%`，不写进程序目录。
- 原有 V0.3 业务主线、人工闸门、效果图分支、返工失效、标准中心全部保留；本版没有改变演示适配器的边界。

## 3. 三种网络场景

| 场景 | 绑定 | 访问口令 | 说明 |
|---|---|---|---|
| 本机模式 | `127.0.0.1` | 不需要 | 只允许这台电脑的浏览器访问；默认方式 |
| 内网共享 | `0.0.0.0` 或指定网卡 | 必须 | 同一局域网设备用内网地址 + 口令登录；只在受信任内网使用 |
| 外网 | 不直接暴露 | 必须 + 外层认证 | 只允许经公司 VPN 或 HTTPS 反向代理进入，禁止直接映射 8765/8766 端口 |

### 3.1 本机模式

- 启动器默认选择“仅本机（推荐）”，端口默认 8765。
- 不监听局域网、不需要口令；服务关闭后端口立即停止监听。
- 页头操作人仍是本地演示身份切换，不是登录用户。

### 3.2 内网共享

![内网共享访问口令登录页](docs/screenshots/login.png)

1. 在启动器选择“内网共享（需口令）”，端口默认 8766，点击“启动服务”。
2. 启动器显示一个或多个内网地址（例如 `http://192.168.1.20:8766`）和访问口令。
3. 同一局域网的其他电脑/手机用浏览器打开内网地址，进入登录页，输入口令。
4. 首次启动如出现 Windows 防火墙提示，只允许 **专用网络**；是否允许由公司 IT 策略决定。启动器不会自动修改防火墙。
5. 内网共享使用同一个数据目录和同一个共享口令，适合小团队试点；不是独立账号、SSO 或生产级 RBAC。页头“演示身份”仍是本地切换，任何持口令的人都能选择演示角色。

实现边界：

- 登录页、健康检查、登录接口和两个登录页静态资源不需要登录；工作台页面、其他 `/static`、所有业务 API（包括成果下载）都受会话保护。
- 直接打开受保护页面会跳转到 `/login`；未登录访问业务 API 返回 `401 auth_required`。
- 口令只以规范化后的值做常量时间比较；会话 Cookie 带 HMAC 签名，并在服务端登记；退出登录会吊销当前会话，更换口令会吊销全部会话。
- `X-Forwarded-Proto: https` 存在时，服务给会话 Cookie 增加 `Secure`；其余情况是 HTTP Cookie。**HTTP 下口令和内容不加密，所以只适用于受信任内网。**
- 重启服务后，服务端内存中的会话全部清空，需要重新输入口令。
- 当前限流按整个服务计数（不是按账号），在共享模式下可能影响所有人的登录尝试；输入正确口令成功登录会清零。该机制是防在线猜测的最小措施。

### 3.3 外网

当前版本**不能也不应该**直接把 8765/8766 映射到公网。外网访问的边界由 IT 控制：

- 推荐 **公司 VPN / 零信任接入**：先进入内网，再使用内网共享模式；
- 或者由 IT 部署 **HTTPS 反向代理**（Nginx、Caddy 等）做证书、访问控制、审计与限流，再转发到只监听回环地址的应用；
- 反向代理必须设置 `X-Forwarded-Proto: https`，否则登录 Cookie 不会带 `Secure`；
- 不要把应用端口直接暴露；不要在无 TLS 的公网使用当前共享口令；
- 外网生产化还需要独立账号、SSO/MFA、权限细粒度、WAF、备份、监控、并发与高可用；这些不在本版范围内。

更完整的边界与 Nginx/Caddy 示例见 [docs/NETWORK_DEPLOYMENT.md](docs/NETWORK_DEPLOYMENT.md)。

### 3.4 命令行 / IT 托管

控制台版（`DesignPlatformServer.exe`）可以直接在 PowerShell 里运行：

```powershell
# 本机模式
DesignPlatformServer.exe --headless --mode desktop --port 8765

# 内网共享：只在回环地址监听，给本机 HTTPS 反向代理转发
DesignPlatformServer.exe --headless --mode lan --host 127.0.0.1 --port 8766

# 内网共享：直接监听局域网
DesignPlatformServer.exe --headless --mode lan --port 8766
```

- `--host` 只允许与 `--headless` 一起使用；`--token` 可指定口令（至少 8 个有效字符），不指定时读取或生成用户目录中的口令。
- `--headless` 在控制台打印地址和口令；窗口版 `DesignPlatform.exe --headless` 同样可用，但没有控制台窗口时输出写入启动器日志。
- `--open-browser` 可让 headless 启动后打开浏览器；`--no-browser` 让窗口启动器不自动打开浏览器。
- 控制台版不带参数时仍会打开桌面启动器；日常桌面使用请直接用桌面快捷方式。

## 4. 十分钟试玩

1. 双击桌面快捷方式，等待浏览器打开首页。
2. **新建项目**：默认演示方案已填好，可保留；可改效果图模式，或勾选一个施工图缺口做阻断测试。
3. 提交后进入项目页，生成启动卡草稿。页头当前演示身份若是“张工 · 项目负责人”，点 **确认启动卡并开始主线**；否则先在页头切换。
4. G-DWG 待审。查看 6 位“演示规则校核”意见后，填/不填意见，点 **通过并继续**。此时会生成 S2 工程算量候选和效果图分支（启用时）。
5. 依次通过 G-QTO、G-COST、G-TEXT；如果效果图是“并行入包”，还需在效果图分支通过 G-RENDER（可与主线并行处理），然后 G-FINAL 才可打包。
6. 终审点 **通过并发布** → 交付状态，下载“完整实施方案包”。
7. **测试返工**：在任意闸门（非终审）点“要求修改”，填写意见。步骤变为“需修改”，点“按意见重新生成候选（新版本）”会生成 v2 并重新待审。终审的“要求修改”要选择回退阶段（S1–S4）；回退后下游步骤变为“已失效”，必须重新生成、重新通过。
8. **测试缺图阻断**：新建项目时勾选“结构计算书缺失”等缺口。启动后 S1 直接“前置阻断”，没有算量/造价/文本任务，页面明确提示“总调度没有创建”。点“演示：补齐缺口并重新送审”模拟补图后生成 v2 并重新 G-DWG。
9. **测试标准中心**：切到“陈工 · 标准管理员”可发布草案；其他人发布会被拒绝。

更细的操作步骤见 [docs/USER_GUIDE.md](docs/USER_GUIDE.md)。内网测试时，先由启动器进入“内网共享”，在另一台设备上打开内网地址并输入口令。

## 5. 角色、闸门与访问口令

页头的“当前操作人”（内网模式下显示为“演示身份”）是**本地演示身份切换**，用于验证职责分离，不是登录后的真实用户；服务器按 `X-Actor-Id` 头校验角色。访问口令只解决“谁能进入这个工作台”，不替代真实身份系统。

| 闸门 | 时点 | 需要角色（本版配置） |
|---|---|---|
| G-DWG | 施工图完整性 | 项目负责人 / 专业校审 |
| G-QTO | 工程算量审核 | 算量负责人 / 项目负责人 |
| G-COST | 造价审核 | 造价负责人 / 项目负责人 |
| G-TEXT | 实施方案文本审核 | 项目负责人 / 专业校审 |
| G-FINAL | 成果包终审 | 项目负责人 |
| G-RENDER | 效果图分支确认 | 项目负责人 / 专业校审 |

每次审批必须匹配当前候选工件 SHA-256；通过后旧候选不可再被重复审批；要求修改的意见会进入新版本演示成果的 `feedback_note` 并可追溯。

## 6. 测试与验收

在 `platform/` 下执行：

```powershell
..\.venv\Scripts\python.exe -m pytest -q
```

如果系统 Python 的 pytest 可用，也可以 `python -m pytest -q`。测试完全离线，不启动浏览器、不调用任何外部服务；包含：

- 项目/启动卡校验；
- 并行入包、单独交付、不启用三种效果图模式的完整主线；
- G-DWG 缺图阻断 + 演示补图重新送审；
- 中间闸门修改 → 新版本；
- 终审回退 S2：S3–S5 版本/签批失效后重建；
- 终审回退 S1：效果图分支一并失效并重新生成；
- 角色校验、闸门重复决定、非法回退目标；
- 标准中心草案/发布/版本替代；
- HTTP API 与静态资源冒烟；
- 内网模式未登录跳转/401、错误口令、Cookie 登录、成果下载保护、退出吊销、旧 Cookie 拒绝、HTTPS 代理 Cookie 标记与登录限流；
- 口令规范化、会话过期/更换口令吊销、口令文件读写、本机/内网绑定规则与端口校验。

当前记录（2026-12-30）：**25 passed**。另用隐藏窗口测试了源码启动器的启动/停止、本机与内网模式切换、登录与更换口令；用打包 EXE 验证了资源、本机主线、成果包下载和认证流程。详见 [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md)。

## 7. 构建与安装

前提：本工作区有 `.venv` 的 Python 3.11+ 和 `.tools\uv\uv.exe`。首次构建会在工作区 `.tmp\pyinstaller-venv` 创建独立打包环境并下载 PyInstaller，不修改项目 `.venv`。

```powershell
cd platform

# 1) 构建两个 EXE 并整理发布目录
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1

# 2) 安装到当前用户程序目录，并在桌面创建快捷方式
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_desktop.ps1
```

说明：

- Windows PowerShell 5.1 读取中文脚本需要 UTF-8 BOM；两个 `.ps1` 已保留 BOM，不要用会去掉 BOM 的编辑器直接覆盖。
- 构建输出在 `platform/release/DesignPlatform/`：`DesignPlatform.exe`（窗口版）、`DesignPlatformServer.exe`（控制台版）、`README.md`、`VERSION`、`docs/`。
- 安装脚本把发布目录复制到 `%LOCALAPPDATA%\Programs\DesignProductionPlatform\`，并创建 `桌面\设计生产智能体平台.lnk`。如应用正在运行，安装脚本会提示先关闭。
- **EXE 不提交到 Git**（体积大、需要按环境重建）；Git 中保留源码、图标、构建脚本和文档。发布副本与安装目录分别由脚本生成。
- 当前没有代码签名证书；需要企业分发时请让 IT 处理签名和 SmartScreen 策略。

源码运行方式（不打包）：

```powershell
cd platform
..\.venv\Scripts\python.exe desktop.py      # 打开桌面启动器
..\.venv\Scripts\python.exe run.py          # 仅命令行本机服务
```

`run.py` 绑定非回环地址时会强制启用访问口令并打印到控制台；显式传 `--auth-token` 也会启用口令。

## 8. 目录结构

```text
platform/
├── desktop.py                     桌面/命令行入口（GUI 按需加载）
├── run.py                         仅命令行本机服务入口
├── start.cmd                      Windows 命令行启动
├── VERSION                        0.3.1
├── pytest.ini
├── platform_app/
│   ├── __init__.py                版本与冻结资源根路径
│   ├── db.py                      SQLite schema、种子用户/标准
│   ├── generator.py               离线演示适配器（明确标识演示数据）
│   ├── service.py                 总调度状态机、闸门、版本失效、标准中心
│   ├── auth.py                    访问口令、会话 Cookie、限流
│   ├── launcher.py                路径/口令/绑定规则、服务器运行封装
│   ├── gui.py                     Tkinter 桌面启动器
│   └── server.py                  ThreadingHTTPServer + 登录保护 + 静态文件
├── web/
│   ├── index.html / app.js / styles.css
│   └── login.html / login.js      内网口令登录页
├── assets/
│   ├── platform.ico               EXE/快捷方式图标
│   └── platform-64.png / platform-256.png
├── scripts/
│   ├── build_exe.ps1              构建窗口版与控制台版 EXE
│   └── install_desktop.ps1        安装并创建桌面快捷方式
├── release/                       构建后的发布副本（被 git 忽略）
├── build/                         打包中间文件（被 git 忽略）
├── tests/                         25 条离线自动化测试
├── docs/
│   ├── ARCHITECTURE.md            架构、数据模型、认证与扩展点
│   ├── USER_GUIDE.md              操作与测试步骤
│   ├── NETWORK_DEPLOYMENT.md      内网/外网/VPN/HTTPS 反向代理边界
│   ├── ACCEPTANCE.md              验收记录与已知边界
│   ├── design/mainline.workflow.yaml  V0.3 主线设计契约
│   └── screenshots/
├── CHANGELOG.md
└── data/                          源码运行时生成，不入库
```

## 9. 本版没有做什么（必须知情）

1. **没有真实专业生产**：施工图、工程量、造价、文本、效果图都是演示适配器生成的演示数据；不能用于报审、施工、计价、结算或合同。文本明确标记“演示占位模板”。
2. **没有模型或工具接入**：未调用 DeepSeek/Kimi/本地模型，未接 CAD/天正 MCP、WorkBuddy、ZCode、Blender、Office/WPS；没有真实定额/价格库。
3. **没有方案文件上传与解析**：项目表单录入方案关键参数，用于驱动演示。真实方案/图纸输入是后续适配器工作。
4. **访问口令不是生产身份系统**：没有独立账号、SSO、MFA、角色与账号绑定、电子签章；页头身份切换仍可用于演示，不能作为真实审批签名。
5. **单机 SQLite + 进程内锁**：适合试点和测试，不是公司级高并发/高可用部署；没有多实例、自动备份恢复、PostgreSQL 迁移或 Windows 服务安装。内网共享适合小团队试点。
6. **没有直接公网加固**：没有 WAF、防 DDoS、独立 HTTPS 终止、强制公网访问控制；外网必须由 VPN 或 IT 的 HTTPS 反向代理承担边界。
7. **标准中心是简化版**：草案/发布/版本替代已做；没有标准正文编辑器、会签流程、生效提醒、培训等。
8. **后续业务线未实现**：施工资料、标书、水利项目设计、公路项目设计只展示入口；水利/公路的领域包、专家池、规范/定额、专门工具尚未接入。
9. **真实实施方案模板未提供**：已保留模板引用、版本和待补字段；正式章节/版式/签字页/文件格式待你提供后替换演示文本。
10. **单文件 EXE 仍使用 PyInstaller 解包**：启动需临时目录可写；企业限制临时目录/WDAC/杀毒策略时，需要 IT 放行或改用签名安装包。

## 10. 向真实版本演进的接口

- **替换演示适配器**：`platform_app/generator.py` 的 `generate_drawings / generate_quantities / generate_cost / generate_text / generate_effect / generate_package` 是步骤级适配点；未来接真实 Agent/工具时，用相同输入输出契约替换，不绕过 G-DWG 与人工闸门。
- **接入模型/工具**：建议在 `service.py` 调适配器层，不把模型调用写进状态机；模型接入必须保留“生成候选 → 硬校验 → 专业校审 → 人工闸门”的顺序。
- **数据库**：当前 `runs/steps/artifacts/gates/expert_reviews/events/standards` 对应 V0.3 的核心台账与模块账概念；演进到 PostgreSQL 时保持 `approved version + sha256` 绑定和失效规则。
- **认证**：`auth.py` 的共享口令只适用于当前阶段；真实公司级部署应替换成组织身份，并把 `X-Actor-Id` 自报身份改成由服务端会话派生的真实用户。反向代理信息（如 `X-Forwarded-For`）当前只用于 Cookie 的 Secure 标记，不用于身份或细粒度信任。
- **后续业务线**：每条线先写业务契约（输入、阶段、产物、标准、人审、模块缺口），复用项目/任务/审批/审计/标准底座；不复制平台。

详细架构见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)，网络部署边界见 [docs/NETWORK_DEPLOYMENT.md](docs/NETWORK_DEPLOYMENT.md)，V0.3 设计契约见 [docs/design/mainline.workflow.yaml](docs/design/mainline.workflow.yaml)。
