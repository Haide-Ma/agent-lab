"""「中昌设计智库」工程设计资料智能体。

模块划分：

* ``prompt``  角色与铁律（固化自原发布包 DSH智能体配置.md）
* ``schema``  知识库表结构（与原桌面版一致）
* ``seed``    46 条内置核验基线（用 AST 从原项目提取）
* ``kb``      只读知识库访问 + 三级检索 + 引用格式化
* ``tools``   暴露给大模型的工具（含路径安全守卫）
* ``cli``     命令行入口（--check / --demo / ask）
"""

from __future__ import annotations

from agent.zhongchang.kb import (
    Citation,
    KnowledgeBase,
    build_seed_db,
    default_kb_path,
    open_kb,
    render_citations,
)
from agent.zhongchang.prompt import SYSTEM_PROMPT

__all__ = [
    "Citation",
    "KnowledgeBase",
    "SYSTEM_PROMPT",
    "build_seed_db",
    "default_kb_path",
    "open_kb",
    "render_citations",
]
