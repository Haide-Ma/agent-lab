# 智能体开发与测试工作区

一个可以直接开工的智能体项目骨架：**LangGraph 图编排 + DeepSeek 模型 + 离线可测的测试体系**。
全部工具都是免安装便携版，放在 `.tools/` 里，**不需要管理员权限，也不改动系统环境**。

> **2026-12-30 · V0.3.1 平台桌面版已加入**：可运行的 Windows 桌面应用（桌面启动器、单文件 EXE、本机/内网共享模式、访问口令登录）位于 [platform/](platform/README.md)。总调度主线、人工闸门、效果图分支、版本失效、标准中心保持不变；当前专业成果由离线演示适配器生成，**不是正式施工图、算量、造价或实施方案**。外网必须经公司 VPN 或 HTTPS 反向代理，不能直接映射端口。查看 [README](platform/README.md)、[网络部署说明](platform/docs/NETWORK_DEPLOYMENT.md) 和 [验收记录](platform/docs/ACCEPTANCE.md)。

---

## 1. 环境构成（已装好，可直接用）

| 组件 | 版本 | 位置 | 说明 |
|---|---|---|---|
| Python | 3.13.18 | `.tools/python/` → `.venv/` | uv 管理的独立解释器 |
| uv | 0.13.13 | `.tools/uv/uv.exe` | 包管理器（venv 里没有 pip，用 `uv pip` 装依赖） |
| git | 2.56.1 | `.tools/git/cmd/git.exe` | MinGit 便携版，已通过 SHA256 校验 |
| gh | 2.106.1 | `.tools/gh/bin/gh.exe` | GitHub CLI 便携版，已通过 SHA256 校验 |
| langgraph | 1.3.0 | `.venv/` | 图编排框架 |
| langchain-core | 1.9.3 | `.venv/` | 消息、工具、模型抽象 |
| langchain-openai | 1.8.8 | `.venv/` | 用 OpenAI 兼容协议接 DeepSeek |
| pytest / ruff | 9.2.0 / 0.17.6 | `.venv/` | 测试与代码检查 |

## 2. 快速开始

```powershell
# ① 每开一个新终端，先引导环境（注意开头的点）
. .\scripts\dev.ps1

# ② 配置密钥：把 .env.example 复制成 .env，填入自己的 DeepSeek Key
Copy-Item .env.example .env
notepad .env

# ③ 离线自检（不联网、不花钱）
python -m agent.main --check

# ④ 跑测试（全部离线，160 个用例）
pytest -q

# ⑤ 真正对话
python -m agent.main "帮我算一下 (12+8)*3/2"
python -m agent.main -i          # 多轮对话
```

> 申请 DeepSeek Key：<https://platform.deepseek.com/api_keys>

## 3. 目录结构

```
.
├── src/agent/
│   ├── config.py    # 配置：从 .env / 环境变量读取，带校验与脱敏
│   ├── llm.py       # 模型工厂（DeepSeek 走 OpenAI 兼容协议）
│   ├── tools.py     # 通用工具集 + 安全边界（AST 求值、路径越界拦截）
│   ├── state.py     # 图状态定义
│   ├── graph.py     # 图组装：agent ↔ tools 循环（提示词可覆盖）
│   ├── main.py      # 通用命令行入口
│   └── zhongchang/  # 中昌设计智库智能体（业务落地）
│       ├── prompt.py   # 角色 / 铁律 / 三级检索 / 回答骨架
│       ├── seed.py     # 46 条核验基线（从原项目 AST 提取）
│       ├── schema.py   # 知识库表结构（与原 EXE 一致）
│       ├── kb.py       # 只读知识库 + 三级检索 + 引用格式化
│       ├── paths.py    # 分区权限守卫（只读 / 仅沙盒可写）
│       ├── tools.py    # 暴露给模型的 6 个工具
│       ├── graph.py    # 中昌智能体图
│       └── cli.py      # --check / --demo / ask / -i
├── tests/
│   ├── conftest.py             # 测试夹具（含自带清理的 workdir）
│   ├── test_config.py          # 配置层
│   ├── test_tools.py           # 通用工具（注入、越界等安全用例）
│   ├── test_graph.py           # 用脚本化假模型驱动整张图，零 API 消耗
│   ├── test_zhongchang.py      # 台账检索 / 版本核验 / 三级检索 / 只读性
│   ├── test_zhongchang_tools.py# 工具输出与路径守卫
│   └── test_zhongchang_cli.py  # 编号抽取 / --demo / --check
├── scripts/dev.ps1  # 环境引导脚本
├── .env.example     # 配置模板
├── pyproject.toml    # 依赖 + pytest + ruff 配置
└── .tools/          # 便携工具链（已 .gitignore，不入库）
```

## 4. 智能体是怎么跑的

```
START ──► agent ──┬──► tools ──┐
          ▲       │            │
          └───────┴──► END ◄───┘
```

* `agent` 节点把「系统提示 + 历史消息」交给模型；模型可以选择**直接回答**或**请求调用工具**。
* 若模型请求了工具，`tools_condition` 把控制流交给 `tools` 节点执行，结果以 `ToolMessage` 回填，
  再回到 `agent`。
* 循环次数由 `AGENT_MAX_ITERATIONS` 限制（映射为 LangGraph 的 `recursion_limit`），
  防止模型陷入无限调用。

## 5. 现有工具

| 工具 | 作用 | 安全设计 |
|---|---|---|
| `get_current_time` | 查指定时区当前时间 | 非法时区返回友好错误 |
| `calculate` | 四则运算 | **不用 `eval`**，走 AST 白名单；禁用属性访问、下标、字符串、函数调用；限制表达式长度与指数大小 |
| `text_stats` | 字符/行/词统计 | 纯函数 |
| `read_project_file` | 读工作区内文件 | `Path.resolve()` 后强制校验在项目根内，拦截 `../` 与绝对路径；限制 512 KB |

### 新增一个工具

在 `src/agent/tools.py` 里加函数并打上 `@tool`，再把它加进文件末尾的 `ALL_TOOLS` 列表即可，
模型会自动看到它。注意：**docstring 就是模型看到的说明，参数必须带类型注解。**

## 6. 测试策略

* **默认全离线**：`tests/test_graph.py` 用一个按脚本返回消息的假模型（`StubChatModel`）驱动真实图，
  既覆盖了「模型要工具 → 工具执行 → 模型总结」的完整链路，又不消耗任何 API 额度。
* **安全用例是重点**：`calculate` 的代码注入、`read_project_file` 的路径穿越都有专门用例。
* **联调**：配置好 `.env` 后，可用 `python -m agent.main "..."` 做真机验证；
  真实模型的频繁测试建议单独打 `@pytest.mark.live` 标记，避免 CI 里跑。

## 7. 中昌设计智库智能体（`agent.zhongchang`）

把原桌面版发布包里的《DSH智能体配置》**真正落成了可运行代码**，
与桌面 EXE 共用同一套业务规则。

| | 桌面 EXE | 本智能体 |
|---|---|---|
| 角色/铁律 | `docs/DSH智能体配置.md` | `prompt.py`（逐条固化） |
| 规范台账 | 内置 46 条基线 | `seed.py`，用 AST 从原 `taxonomy.py` 提取，一字未改 |
| 检索 | SQLite 三级检索 | `kb.py`，读写分离、`PRAGMA query_only` 强制只读 |
| 写入 | 人工确认 | 只有 `write_to_sandbox`，且仅限 `99_临时沙盒` / `04_AI预处理` |

### 跑一遍（不需要 API Key）

```powershell
. .\scripts\dev.ps1
python -m agent.zhongchang --check                     # 环境 + 台账 + 工具自检
python -m agent.zhongchang --demo                      # 4 个内置问题跑完整链路
python -m agent.zhongchang --demo "16G101-1 还能用吗？"
```

`--demo` 不调用大模型，只跑「版本核验 → 台账检索 → 三级检索 → 引用组装」，
用来验证数据通路与引用格式。配好 Key 后可真实问答：

```powershell
python -m agent.zhongchang "GB 50016 里防火分区怎么划分？"
python -m agent.zhongchang -i                           # 多轮对话
```

### 铁律怎么落到代码里

| 铁律 | 代码落点 |
|---|---|
| 只能发现/上报/隔离，删除替换必须人工确认 | 库以 `?mode=ro` + `PRAGMA query_only=1` 打开，`DELETE`/`UPDATE` 直接抛错（有测试） |
| 回答必须给标准号/页码/路径 | `Citation.render()` 统一产出引用；工具返回文本已带定位 |
| 不编造标准号 | 无命中时明确回「资料不足，不要编造」；未收录编号直接告知 |
| 不做纯向量 | 结构化只作闸门，必须有编号/关键词/语义信号才召回（有测试） |
| 只做设计不做施工 | 固化在系统提示词的 `ROLE` 段 |

### 接你自己的真实资料库

默认用内置 46 条基线建库到 `.tools/zc-kb/kb.sqlite3`。要接桌面版导出的真实库，
把环境变量指向**副本**：

```powershell
$env:ZC_KB_PATH = "D:\资料库\05_开发与应用\04_发布包\中昌设计智库\ZhongchangDesignKB_data\kb.sqlite3"
```

> 智能体始终只读打开，不会写回原件库。

## 8. 脚本说明

| 脚本 | 作用 |
|---|---|
| `scripts\dev.ps1` | 引导环境：PATH / PYTHONPATH / UTF-8 / 工具缓存目录（需 dot-source：`. .\scripts\dev.ps1`） |
| `scripts\dev.cmd` | **双击即可**打开一个已配置好的 PowerShell 窗口 |
| `scripts\github-connect.ps1` | 用 SSH 检测 GitHub 身份并配置 remote |
| `scripts\github-connect.cmd` | 上面那个的包装器，双击运行，可带 `-Push` |

> **为什么要 `.cmd` 包装**：本机禁止直接执行未签名的 `.ps1`（会报「未对文件进行数字签名」），
> 但显式传 `-ExecutionPolicy Bypass` 就能正常运行。`.cmd` 里已经带了这个参数。
>
> **`.ps1` 必须保存为 UTF-8 with BOM**：Windows PowerShell 5.1 在没有 BOM 时会按 GBK 读文件，
> 中文会变乱码并破坏语法。用 VS Code 编辑时注意右下角编码保持 `UTF-8 with BOM`。

## 9. GitHub 接入现状

本机到 GitHub 的网络是**部分可达**，实测结论：

| 端点 | 状态 |
|---|---|
| `api.github.com:443` | ✅ 正常 |
| `github.com` 真实 IP（钉 IP 时） | ✅ git 传输协议可用 |
| `github.com` 域名解析 | ⚠️ 被污染，解析到 `57.155.223.240` 黑洞 IP |
| `github.com/login/oauth/access_token` | ❌ 持续超时（设备码登录换令牌失败） |
| `ssh.github.com:22` / `:443` | ✅ 可用（已实测握手成功） |
| `github.com:22` | ✅ 可用（已实测握手成功） |

因此本项目**采用 SSH 方式接入**，不用 HTTPS、也不用 `gh auth login` 的设备码流程。

**接入结果（已完成）**

| 项 | 值 |
|---|---|
| GitHub 账号 | `Haide-Ma` |
| 远程仓库 | <https://github.com/Haide-Ma/agent-lab>（Private） |
| remote | `git@github.com:Haide-Ma/agent-lab.git` |
| 传输协议 | SSH（实测推送成功） |
| 私钥 | `.tools\ssh\id_ed25519`（无口令，仅存本机，已 gitignore） |
| 公钥 | `.tools\ssh\id_ed25519_pub.txt`（已登记到 GitHub 账号） |

日常操作：

```powershell
. .\scripts\dev.ps1
git add -A
git commit -m "改动说明"
git push
```

> **⚠️ 在 DeepSeek Harness 沙箱里推送会失败**，报错形如
> `sh.exe: fatal error - couldn't create signal pipe, Win32 error 5`。
> 这是沙箱禁止辅助进程创建管道导致的，与网络、凭据都无关。
> **在你自己的 PowerShell 窗口里（用 `scripts\dev.cmd` 打开）git push 完全正常。**
> 若确实需要我在沙箱里推送，我会临时申请一次放宽权限。

## 10. 常见问题

**Q：为什么 venv 里没有 `pip`？**
uv 创建的虚拟环境默认不装 pip，这是刻意的。装依赖用 `uv pip install --python .venv\Scripts\python.exe <包名>`。

**Q：中文输出是乱码？**
先执行 `. .\scripts\dev.ps1`，它会设置 `PYTHONUTF8=1`。或者手动 `$env:PYTHONUTF8=1`。

**Q：`zoneinfo` 报找不到时区？**
Windows 不自带 IANA 时区库，已把 `tzdata` 加入依赖；若在新机器上，记得装 `tzdata`。

**Q：`.tools/` 和 `.venv/` 要提交到仓库吗？**
不要，已经在 `.gitignore` 里排除。换机器时重新跑一遍便携工具下载即可。
