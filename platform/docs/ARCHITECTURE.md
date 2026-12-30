# V0.3.1 桌面 / 内网 MVP 架构说明

> 本文件描述**已实现**的 v0.3.1 桌面 / 内网 MVP，和尚未实现的边界。
> 设计来源：V0.3 总调度主线契约；实现有意保持小而清晰，便于真实适配器逐块替换。

## 1. 目标与边界

实现目标：

1. 固定 V0.3 业务顺序：**启动卡+设计方案 → 施工图完整 → G-DWG → 工程算量 → G-QTO → 造价 → G-COST → 文本 → G-TEXT → 打包 → G-FINAL**；
2. 效果图从 G-DWG 后分出，支持并行入包/单独交付/不启用，不阻塞算量主线；
3. 人工闸门、角色校验、审批绑定摘要、返工与下游失效必须真实可验证；
4. 用演示适配器跑通全流程，给后续真实模型、CAD、算量/造价引擎留出稳定接口。

明确未实现：真实出图、真实工程量/造价/文本/效果图生成、真实模板、真实标准/定额库、模型与工具适配、独立账号/SSO/MFA、生产级高可用。

## 2. 运行形态

```text
desktop.py / DesignPlatform.exe
  └─ platform_app.launcher：模式/端口/口令路径/ServerRuntime（不依赖 Tk）
        └─ platform_app.gui（仅 GUI 时按需导入）：Tkinter 启动器

浏览器（原生 JS 工作台，hash 路由）
        │ HTTP JSON API + 可选会话 Cookie + X-Actor-Id 演示身份
        ▼
platform_app.server（ThreadingHTTPServer；本机 127.0.0.1，内网 0.0.0.0 并启用 AuthManager）
        │
        ▼
platform_app.service（总调度状态机 + 角色/闸门/版本规则，进程内 RLock）
        │                         │
        ▼                         ▼
platform_app.generator       SQLite（<data>/platform.db） + 成果文件（<data>/projects/...）
（离线演示适配器）             users/projects/kickoff_cards/runs/steps/artifacts/gates/
                              expert_reviews/standards/events
```

- **源码运行零第三方依赖**：只用 Python 3.11+ 标准库。EXE 由 PyInstaller 打包解释器、Tk 和标准库运行库，应用代码仍不依赖第三方包。前端无构建、无外部 CDN、无外部字体。
- **工作台/API 是唯一受信路径**：浏览器不做状态判断；所有迁移由服务层 `PlatformService` 完成。
- **演示适配器**：只负责产生候选文件与摘要数据；不直接改 `steps/artifacts/gates`，也不写发布状态。真实适配器应保持相同边界。
- **访问口令不是身份系统**：`auth.py` 只验证共享入口口令；页头 `X-Actor-Id` 仍是演示身份。持口令者可切换演示角色，不能把它当作公司级登录/签章。

## 3. 数据模型（已实现）

| 表 | 对应设计概念 | 说明 |
|---|---|---|
| `users` | 演示角色 | 固定操作人：项目负责人、专业校审、算量负责人、造价负责人、标准管理员、平台管理员 |
| `projects` | 项目 | 编号、名称、状态、负责人 |
| `kickoff_cards` | 启动卡 | 范围、模板引用、效果图模式、方案 JSON、受保护要素 JSON、内容哈希、确认人/时间 |
| `runs` | 一次主线运行 | 每项目一个 run；状态、当前步骤、交付时间 |
| `steps` | 模块步骤 | 主线 S1–S5、效果图 ER；`attempt_no` 版本号、状态、当前工件、阻断原因 |
| `artifacts` | 成果版本 | 版本、状态、文件、SHA-256、摘要、数据 JSON、生产者 |
| `gates` | 人工闸门 | 与工件摘要绑定；通过/要求修改/失效；签批人、意见、终审回退目标 |
| `expert_reviews` | 评审 panel 演示记录 | G-DWG 六专业校核摘要与 findings；仅演示规则 |
| `standards` | 标准/模板中心 | 编号、版本、状态（draft/published/superseded）、内容摘要、发布人/时间 |
| `events` | 审计时间线 | 项目创建、启动卡确认、生成、闸门、返工、失效、交付、标准草案/发布 |

**版本与追溯**：

- 工件的 `(run_id, step_key, version)` 唯一；每次重新生成递增 `attempt_no` 并产生新 `artifacts` 行。
- 候选被修改/被退回时保留旧行，状态变为 `superseded` 或 `invalidated`；不物理删除。
- 闸门记录保留旧决定；当前动作取决于步骤的当前 `artifact_id` 与 `gates.status='pending'`。
- 这是 V0.3 数据模型的最小实现；没有直接实现 PostgreSQL schema、domain/agent registry 表或真正的业务模块 schema；`steps/artifacts` 是面向 MVP 的收敛模型。

## 4. 主线状态机

### 4.1 步骤与闸门

| 步骤 | 主责适配器 | 输出 schema | 下游前置 | 闸门 | 通过后的动作 |
|---|---|---|---|---|---|
| S1_DWG | A-PR-DWG（演示） | `construction_drawing_package.v1`（ZIP） | 启动卡确认 + 冻结方案 | G-DWG | 生成 S2 候选；效果图启用时同时生成 ER 候选 |
| S2_QTO | A-PR-QTO（演示） | `quantity_takeoff.v1`（CSV） | S1 **approved** + 审批元数据 | G-QTO | 生成 S3 候选 |
| S3_COST | A-PR-COST（演示） | `cost_result.v1`（JSON） | S2 **approved** | G-COST | 生成 S4 候选 |
| S4_TEXT | A-PR-TEXT（演示/占位模板） | `implementation_plan_document.v1`（Markdown） | S1+S2+S3 **approved** + 模板引用 | G-TEXT | 依据效果图模式决定立即打包或等待 effect |
| ER_RENDER | A-PR-RENDER（演示） | `effect_render_package.v1`（SVG） | S1 **approved** | G-RENDER | 若并行入包且主线 S1–S4 均已批准，触发 S5 |
| S5_PACKAGE | 工作台打包 | `final_implementation_package.v1`（ZIP + manifest） | S1–S4 **approved**；并行模式还需 ER **approved** | G-FINAL | 发布并交付；回退时进入返工流程 |

### 4.2 步骤状态

`pending` → `waiting_gate` → `approved`；异常/返工分支：

- `waiting_gate` + 要求修改 → `changes_requested` → 重新生成 → `waiting_gate`（新版本）；
- S1 首次施工图深度检查不通过 → `blocked`（不创建闸门、不创建下游）→ 演示补图重新生成 → `waiting_gate`；
- 终审回退目标步骤 → 目标 `changes_requested`，下游主线步骤 `invalidated`；目标重新批准后下游以新版本重新生成并过门。

### 4.3 效果图并发/汇合

- **parallel_in_package**：G-DWG 通过时同时生成 S2 与 ER；S2–S4 一路独立推进。S4 批准后若 ER 未批准，run 置 `waiting_dependency`，不生成 S5。ER 批准后生成 S5（打包等待效果图）。ER 不会阻塞 QTO/COST/TEXT。
- **separate_deliverable**：ER 只是独立分支；主线 S5/G-FINAL 不等 ER、不纳入它；ER 可独立批准/修改/迭代。
- **disabled**：不创建 ER 步骤；最终 manifest 明确 `inclusion=disabled, skipped=true`。

### 4.4 审批与角色

| 闸门 | 允许角色（实现值） |
|---|---|
| G-DWG | project_owner, discipline_reviewer |
| G-QTO | qty_lead, project_owner |
| G-COST | cost_lead, project_owner |
| G-TEXT | project_owner, discipline_reviewer |
| G-FINAL | project_owner |
| G-RENDER | project_owner, discipline_reviewer |

- API 从 `X-Actor-Id` 取本地演示身份；没有该头返回 401；角色不符返回 403；错误信息说明需要角色。
- 内网模式另有共享访问口令和会话 Cookie；它只保护入口，不改变 `X-Actor-Id` 的演示语义，也不是独立账号、SSO 或电子签章。
- 本机模式不启用访问口令；绑定非回环地址时强制启用。
- 审批前校验：闸门必须 `pending`、步骤当前 `artifact_id` 匹配、SHA-256 匹配；通过或要求修改都不可重复处理同一闸门。
- 终审要求修改必须指定 `target_step ∈ {S1_DWG,S2_QTO,S3_COST,S4_TEXT}`；非法目标返回 400，闸门保持 pending。

### 4.5 返工与失效规则（实现）

| 操作 | 状态变化 |
|---|---|
| 非终审闸门 `changes_requested` | 闸门 `changes_requested`；当前工件 `superseded`；步骤 `changes_requested`；不创建下游 |
| 对 `changes_requested` / `blocked` 步骤重新生成 | `attempt_no+1`；生成新工件/新版本；建立新的 pending gate；旧工件/旧闸门保留 |
| G-FINAL 回退 T | G-FINAL 闸门 `changes_requested` 且记录 target；T 步骤 `changes_requested`；主线 S≥T 下游 `invalidated`；其当前批准/候选工件 `invalidated`；这些步骤的已批准/待审闸门 `invalidated`；`delivered_at` 清空 |
| G-FINAL 回退 S1 | 效果图分支步骤/工件/闸门一并 `invalidated`；S1 重新批准后 ER 与 S2 都以新版本重新生成 |
| 回退后重新批准 | 下游 `invalidated` 步骤在上一级批准后被 `_ensure_step` 递增 attempt 并重新生成，必须逐个重新过闸门 |
| 新生成/重生成 S1 | 首次 `attempt_no=1` 使用启动卡缺口作为演示施工图缺口；后续 attempt 忽略缺口模拟“补齐”；重新生成仍须 G-DWG |

## 5. 演示适配器与真实替换点

`platform_app/generator.py` 中每个函数对应一个步骤契约，返回：

```json
{"summary": "...", "data": {}, "file": {"name": "xxx", "content": "bytes", "media_type": "..."}}
```

适配器只拿到上游已批准工件摘要/哈希与任务参数；服务层负责写文件、计算 SHA-256、建 `artifacts`、开闸门。替换真实适配器时：

- **不要**让适配器直接写 `artifacts/gates/steps`；保持服务层状态机唯一。
- **不要**绕过 `upstreamMustBeApproved`、`drawing_depth_complete`、闸门角色或摘要校验。
- 真实 CAD/模型/算量/计价会成为较慢异步任务时，将 `_generate` 改成 `queued/leased/running` 异步执行并保留同一 `attempt_no`/哈希/闸门语义；MVP 当前为同步生成。
- 当前 G-DWG 的六专业评审是**演示规则**（`review_drawings`）：只检查演示清单缺项；真实评审 panel 应走 V0.2 `review.workflow.yaml`（独立专家意见、汇总、主持、修订、复审）。
- 文本的章节是占位结构，`template_pending=true`；真实模板由用户提供后，以模板版本接入并替换 `generate_text`。

## 6. 台账与审计

- 计算/执行的核心结果：`steps`、`artifacts`、`gates`、`expert_reviews`（对应模块执行账）。
- 唯一贯穿的审计：`events`（项目创建、启动卡确认、生成、闸门、返工、失效、交付、标准草案/发布）。
- 标准中心使用独立 `standards` 表，发布同编号新版本会把旧 published 版本置为 `superseded`。
- 文件保存于 `<data>/projects/<project_id>/artifacts/<step_key>/v<n>/<file>`；数据库中的路径为相对数据目录的路径；下载时再次校验路径不越界。
- 源码运行时数据目录默认 `platform/data/`；EXE 运行时默认 `%LOCALAPPDATA%\DesignProductionPlatform\data`。两者都可用 `PLATFORM_DATA_DIR` 覆盖。重置数据只需停止服务后清空数据目录；不要提交运行数据。

## 7. 桌面、访问口令与打包（v0.3.1 新增）

### 7.1 入口与线程

- `desktop.py` 是 EXE 入口：无参数打开 Tkinter 启动器；`--headless` 走命令行服务。`--host` 仅允许 headless，避免界面模式与监听规则不一致。
- `platform_app.launcher` 不导入 tkinter，负责应用目录、令牌文件、端口/绑定规则、单实例互斥、启动日志以及 `ServerRuntime`。无控制台的窗口版 EXE 将 stdio 重定向到 `%LOCALAPPDATA%\DesignProductionPlatform\logs\launcher.log`。
- `platform_app.gui` 在 `desktop.main` 中按需导入；它只通过 `ServerRuntime` 调用服务，不直接写数据库。
- 服务由 `ThreadingHTTPServer` 在后台 daemon 线程运行；关闭启动器窗口时调用 `shutdown()`/`server_close()` 并 join 线程。项目业务线程同步执行演示适配器，状态写入受服务层 `RLock` 保护。

### 7.2 运行模式与监听

| 模式 | 默认绑定 | 默认端口 | 访问口令 | 说明 |
|---|---|---:|---|---|
| desktop | `127.0.0.1` | 8765 | 无 | 本机浏览器；不监听局域网 |
| lan | `0.0.0.0` | 8766 | 强制 | headless 可指定 `--host 127.0.0.1` 供本机反向代理 |

- 窗口启动器端口被占用时，在请求端口起最多尝试 20 个后续端口，并在状态栏/页脚提示实际端口。
- 控制台/反向代理场景不自动跳端口，端口冲突应显式失败，由 IT 修正。
- 当前仅支持 IPv4；`resolve_binding()` 拒绝 IPv6 监听地址。

### 7.3 访问口令与会话

- `AuthManager` 将用户输入规范化（去空格/连字符、大写）后做常量时间比较；默认生成 16 个十六进制有效字符，按 4 位分组显示。
- 登录成功后生成随机会话 ID，Cookie 值为 `会话ID.HMAC-SHA256(会话ID)`；会话 ID→到期时间登记在进程内存中，默认 8 小时。
- Cookie 属性：`HttpOnly`、`SameSite=Lax`、`Path=/`、`Max-Age`；请求带 `X-Forwarded-Proto: https` 时附加 `Secure`。
- 退出调用 `revoke_session()`；更换口令调用 `rotate_token()`，同时清空全部会话和登录失败计数；服务重启也会丢失全部会话。
- 登录失败按整个服务在滚动 60 秒窗口内限制 8 次，超限返回 429 和 `Retry-After`。正确登录会清零失败计数。
- 认证检查发生在路由前：健康检查、`/login`、登录接口、登录页必需的两个静态文件公开；其他页面未登录跳转 `/login`，其他 API/静态资源返回 401。受保护 POST 在读取请求体前就拒绝。
- Cookie 不用于角色授权；角色仍来自 `X-Actor-Id`，这是本阶段的明确限制。浏览器层面不实现 CSRF token，依赖 SameSite=Lax、JSON 提交和同源 CSP；外网必须由 VPN/反向代理再加边界。

### 7.4 数据与冻结资源路径

| 运行形态 | 只读资源 | 数据目录 | 令牌/日志 |
|---|---|---|---|
| 源码 | `platform/` | `platform/data/` | `%LOCALAPPDATA%\DesignProductionPlatform\`（可用 `PLATFORM_APP_HOME` 覆盖） |
| PyInstaller EXE | `sys._MEIPASS`（Web、VERSION、assets） | `%LOCALAPPDATA%\DesignProductionPlatform\data` | `%LOCALAPPDATA%\DesignProductionPlatform\{access-token.txt,logs\}` |

- `platform_app.__init__.resource_root()` 在冻结时返回 `_MEIPASS`，源码时返回 `platform/`；`version()` 和 `server.WEB_ROOT` 使用它。
- 数据默认目录在冻结时使用用户应用数据目录，避免写入只读的 EXE 解包目录；源码运行时保持 `platform/data/`。
- `PLATFORM_DATA_DIR` 可覆盖数据目录，`PLATFORM_APP_HOME` 可覆盖令牌/日志根目录（自动化测试使用）。

### 7.5 EXE 构建

- `scripts/build_exe.ps1` 在 `.tmp/pyinstaller-venv` 建立独立打包环境（不改项目 `.venv`），先构建 `DesignPlatform.exe`（`--windowed`），再构建 `DesignPlatformServer.exe`（`--console`）。
- 两个 EXE 均为单文件，打包 `web/`、`assets/`、`VERSION`，并带 Windows 文件版本信息和平台图标。
- `scripts/install_desktop.ps1` 复制发布目录到 `%LOCALAPPDATA%\Programs\DesignProductionPlatform`，并在当前用户桌面创建 `设计生产智能体平台.lnk`；它不创建系统服务、不改防火墙、不写注册表自启动。
- 构建产物、发布目录与 PyInstaller 临时文件由 `platform/.gitignore` 忽略，不提交 Git。

## 8. 扩展路线（未实现）

1. **真实模型与工具适配层**：DeepSeek Flash/Pro 路由、Kimi 默认关闭旁路、天正 MCP/CAD、Blender MCP、Office/WPS 隔离回退；必须遵守 V0.1/V0.2 文件只读、受保护要素、模型降级边界。
2. **真实异步任务队列与租约**：把当前进程内同步生成演化为可恢复任务；保留 approve/摘要/失效语义，增加 `queued/leased` 等状态与恢复测试。
3. **模块化数据库**：按 V0.3 设计拆成 core + module schemas / PostgreSQL；当前 SQLite 是单机简化。
4. **公司级身份与权限**：真实登录/组织/项目成员/审计/签名；不能继续依赖 `X-Actor-Id` 自报身份。
5. **标准制定工作流**：当前只有草案/发布/替代；尚缺提案—专业委员会评审—版本发布—执行检查的完整流程。
6. **后续业务线**：施工资料、标书、水利项目设计、公路项目设计各自需要业务契约、领域包、专家、模板/定额/规范与专门模块；本版仅保留入口展示，未实现。
