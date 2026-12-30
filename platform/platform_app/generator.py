"""Offline demo adapters for the V0.3 mainline.

IMPORTANT
---------
These adapters deliberately generate *demo* artifacts so the platform's
workflow, gates, versioning and handoff can be tested without CAD, Office,
quota databases, real drawing-production models or a template. Every file is
marked as demonstration data. They must not be treated as engineering
drawings, quantities, costs or a formal implementation plan.

Real adapters plug into the same step keys and artifact contracts later.
"""

from __future__ import annotations

import csv
import html
import io
import json
import zipfile
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from . import version as _version


DEMO_WARNING = (
    f"【演示数据】本成果由 V{_version()} 桌面/内网 MVP 的离线演示适配器生成，"
    "仅用于验证总调度主线、人工闸门、版本与交接；不是正式工程文件。"
    "正式施工图、算量、造价与实施方案须由相应专业人员按正式模板和依据完成并签审。"
)


def _dec(value: Any) -> Decimal:
    return Decimal(str(value))


def _q(value: Decimal, places: str = "0.01") -> Decimal:
    return value.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _money(value: Decimal) -> str:
    return f"{_q(value):,.2f}"


def _ref(standards: dict[str, dict[str, Any]], code: str) -> dict[str, str]:
    row = standards.get(code) or {}
    return {
        "code": code,
        "version": str(row.get("version") or "未发布"),
        "title": str(row.get("title") or code),
    }


def _file_json(name: str, data: Any) -> dict[str, Any]:
    content = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    return {"name": name, "content": content, "media_type": "application/json"}


def _file_bytes(name: str, text: str, media_type: str, encoding: str = "utf-8") -> dict[str, Any]:
    return {"name": name, "content": text.encode(encoding), "media_type": media_type}


def _zip_bytes(entries: list[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries:
            zf.writestr(name, content)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# S1 施工图设计
# ---------------------------------------------------------------------------

DRAWING_SETS: dict[str, list[tuple[str, str, str]]] = {
    "建筑": [
        ("建施-01", "总平面图", "图纸"),
        ("建施-02", "各层平面图", "图纸"),
        ("建施-03", "立面图", "图纸"),
        ("建施-04", "剖面图", "图纸"),
        ("建施-05", "节点详图", "图纸"),
        ("建施-06", "门窗表", "表"),
        ("建施-07", "装修表", "表"),
    ],
    "结构": [
        ("结施-01", "结构设计总说明", "说明"),
        ("结施-02", "基础平面图", "图纸"),
        ("结施-03", "各层结构平面图", "图纸"),
        ("结施-04", "构件配筋图", "图纸"),
        ("结施-05", "结构节点详图", "图纸"),
        ("结施-06", "结构计算书", "计算书"),
    ],
    "给排水": [
        ("水施-01", "给排水设计说明", "说明"),
        ("水施-02", "各层给排水平面图", "图纸"),
        ("水施-03", "给排水系统原理图", "图纸"),
        ("水施-04", "卫生间大样图", "图纸"),
        ("水施-05", "设备材料表", "表"),
    ],
    "暖通": [
        ("暖施-01", "暖通设计说明", "说明"),
        ("暖施-02", "各层通风平面图", "图纸"),
        ("暖施-03", "防排烟系统图", "图纸"),
        ("暖施-04", "设备表", "表"),
        ("暖施-05", "负荷计算书", "计算书"),
    ],
    "电气": [
        ("电施-01", "电气设计说明", "说明"),
        ("电施-02", "各层照明/动力平面图", "图纸"),
        ("电施-03", "配电系统图", "图纸"),
        ("电施-04", "防雷接地平面图", "图纸"),
        ("电施-05", "消防电气系统图", "图纸"),
        ("电施-06", "主要设备材料表", "表"),
    ],
}

GAP_RULES: list[tuple[str, str | None, list[str]]] = [
    ("建筑节点详图不完整", "建筑", ["节点详图"]),
    ("结构计算书缺失", "结构", ["计算书"]),
    ("给排水系统图缺失", "给排水", ["系统"]),
    ("暖通防排烟系统图缺失", "暖通", ["防排烟系统图"]),
    ("电气配电系统图缺失", "电气", ["配电系统图"]),
    ("门窗表/设备材料表不完整", None, ["门窗表", "设备材料表", "设备表"]),
]


def _drawing_preview_svg(scheme: dict[str, Any], register: list[dict[str, Any]], version: int) -> str:
    """A schematic demo overview. It is labelled as a non-formal demo drawing."""

    floors = int(scheme.get("floors") or 1)
    footprint = float(scheme.get("footprint_area") or 0)
    gfa = float(scheme.get("gfa") or 0)
    missing = [r for r in register if r["status"] == "missing"]
    notes = "；".join(f"{r['drawing_no']} {r['name']}" for r in missing[:3])
    if len(missing) > 3:
        notes += f" 等 {len(missing)} 项"
    if not notes:
        notes = "演示清单未标记缺项；正式完整性由专业校审人确认"
    e = html.escape
    title = e(f"{scheme.get('scheme_name') or '设计方案'}")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 760" role="img" aria-label="演示施工图总览">
  <defs>
    <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">
      <path d="M24 0H0V24" fill="none" stroke="#d8e2ea" stroke-width="1"/>
    </pattern>
  </defs>
  <rect width="1200" height="760" fill="#fbfaf5"/>
  <rect x="34" y="34" width="1132" height="692" fill="url(#grid)" stroke="#1f3b54" stroke-width="2"/>
  <text x="60" y="82" font-family="Microsoft YaHei, sans-serif" font-size="28" font-weight="700" fill="#12283b">施工图总览 · {title}</text>
  <text x="60" y="112" font-family="Microsoft YaHei, sans-serif" font-size="15" fill="#547086">演示用 · 非正式施工图 · 版本 v{version}</text>
  <g font-family="Microsoft YaHei, sans-serif" font-size="14" fill="#415a6e">
    <rect x="120" y="300" width="520" height="220" fill="#e6efe9" stroke="#26707a" stroke-width="3"/>
    <text x="145" y="333" font-size="18" font-weight="700" fill="#1d4e59">拟建建筑（方案 → 施工图深化）</text>
    <text x="145" y="362">层数：{floors} 层　基底面积：{footprint:,.0f} m²　总建筑面积：{gfa:,.0f} m²</text>
    <text x="145" y="390">结构形式：{e(str(scheme.get('structure_type') or '—'))}</text>
    <rect x="145" y="420" width="180" height="70" fill="none" stroke="#26707a" stroke-dasharray="8 6"/>
    <text x="160" y="461" font-size="13">专业协同 / 节点详图</text>
    <path d="M40 265H1160" stroke="#b45b42" stroke-width="8" opacity=".8"/>
    <text x="60" y="252" fill="#9f4b35" font-weight="700">外部道路（受保护要素·冻结）</text>
    <path d="M860 165C960 210 950 295 1140 320" fill="none" stroke="#4f8cb5" stroke-width="18" opacity=".65"/>
    <text x="880" y="155" fill="#3d7193" font-weight="700">河道（受保护要素·冻结）</text>
    <path d="M120 590H1080" stroke="#c8a543" stroke-width="3" stroke-dasharray="14 8"/>
    <text x="120" y="618" fill="#866b1f" font-weight="700">高压线走廊（受保护要素·冻结·仅示位置）</text>
    <rect x="905" y="430" width="195" height="78" fill="#f3e5bf" stroke="#a67a22"/>
    <text x="925" y="463" fill="#6f4f12" font-size="14">G-DWG 校审 · 待人工签审</text>
    <text x="925" y="486" fill="#6f4f12" font-size="12">施工图深度：待核</text>
    <rect x="60" y="660" width="1080" height="42" fill="#f7ded3" stroke="#b44327"/>
    <text x="76" y="687" fill="#8d2f1c" font-size="14">缺口 / 待核：{e(notes)}</text>
  </g>
  <text x="60" y="732" font-family="Microsoft YaHei, sans-serif" font-size="12" fill="#728697">本图仅为演示流程的示意，不表达真实几何、尺寸、坐标或正式出图内容。</text>
</svg>
"""


def generate_drawings(
    project: dict[str, Any],
    scheme: dict[str, Any],
    template_ref: str,
    version: int,
    standards: dict[str, dict[str, Any]],
    gaps: list[str],
) -> dict[str, Any]:
    gaps = [str(g) for g in gaps if str(g).strip()]
    missing_keys: dict[tuple[str, str], str] = {}
    for gap, discipline, tokens in GAP_RULES:
        if gap in gaps:
            for disc, items in DRAWING_SETS.items():
                if discipline is not None and disc != discipline:
                    continue
                for drawing_no, name, _kind in items:
                    if any(token in name for token in tokens):
                        missing_keys[(disc, drawing_no)] = gap

    register: list[dict[str, Any]] = []
    discipline_counts: dict[str, dict[str, int]] = {}
    for disc, items in DRAWING_SETS.items():
        present = 0
        for drawing_no, name, kind in items:
            gap = missing_keys.get((disc, drawing_no))
            status = "missing" if gap else "complete"
            if not gap:
                present += 1
            register.append(
                {
                    "discipline": disc,
                    "drawing_no": drawing_no,
                    "name": name,
                    "kind": kind,
                    "status": status,
                    "gap": gap,
                }
            )
        discipline_counts[disc] = {"total": len(items), "complete": present}

    missing_count = sum(1 for r in register if r["status"] == "missing")
    complete = (len(gaps) == 0) and (missing_count == 0)
    standard_refs = [
        _ref(standards, "STD-DWG-DEPTH"),
        _ref(standards, "STD-REVIEW-PANEL"),
    ]
    summary = (
        f"施工图成果包（演示）v{version}：清单共 {len(register)} 项，"
        f"缺项 {len(gaps)} 项；{'达到演示完整标准' if complete else '未达完整施工图深度，G-DWG 不可提交'}。"
    )
    data = {
        "demo": True,
        "warning": DEMO_WARNING,
        "version": version,
        "complete": complete,
        "gaps": gaps,
        "missing_count": missing_count,
        "drawing_register": register,
        "discipline_counts": discipline_counts,
        "scheme_name": scheme.get("scheme_name"),
        "floors": scheme.get("floors"),
        "footprint_area": scheme.get("footprint_area"),
        "gfa": scheme.get("gfa"),
        "structure_type": scheme.get("structure_type"),
        "template_ref": template_ref,
        "standard_refs": standard_refs,
        "protected_elements_note": "总图布局、门位、外部道路、河道、高压线按冻结方案保持不变；演示适配器不修改方案几何。",
    }
    preview = _drawing_preview_svg(scheme, register, version)
    register_json = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    readme = (
        f"{project.get('name')} · 施工图成果包（演示）v{version}\n"
        f"{DEMO_WARNING}\n\n"
        "包内文件：\n- drawing_register.json：图纸/说明/计算书/表格清单与缺口\n"
        "- drawing_overview.svg：演示用示意总览，不是正式施工图\n"
        "- README.txt：本说明\n"
    ).encode("utf-8")
    zipped = _zip_bytes(
        [
            ("drawing_register.json", register_json),
            ("drawing_overview.svg", preview.encode("utf-8")),
            ("README.txt", readme),
        ]
    )
    return {
        "summary": summary,
        "data": data,
        "file": {
            "name": f"施工图成果包_v{version}.zip",
            "content": zipped,
            "media_type": "application/zip",
        },
    }


def review_drawings(
    scheme: dict[str, Any], drawing_data: dict[str, Any], version: int
) -> list[dict[str, Any]]:
    """Deterministic demo panel. It is not a substitute for professional review."""

    experts = [
        ("ARCH", "建筑", "建筑专家"),
        ("STRU", "结构", "结构专家"),
        ("PLUMB", "给排水", "给排水专家"),
        ("HVAC", "暖通", "暖通专家"),
        ("ELEC", "电气", "电气专家"),
        ("COST", "造价", "造价专家"),
    ]
    register = drawing_data.get("drawing_register", [])
    gaps = drawing_data.get("gaps", [])
    reviews: list[dict[str, Any]] = []
    for code, discipline, expert_name in experts:
        findings: list[dict[str, str]] = []
        if discipline == "造价":
            if gaps:
                findings.append(
                    {
                        "severity": "blocker",
                        "title": "施工图缺项导致无法完整算量计价",
                        "detail": f"当前存在 {len(gaps)} 项施工图缺口；造价专业前置不具备。",
                    }
                )
            else:
                findings.append(
                    {
                        "severity": "note",
                        "title": "演示校核通过",
                        "detail": "图纸清单未标缺项，可进入后续算量；正式评审仍需造价专业人员复核。",
                    }
                )
        else:
            missing = [
                r
                for r in register
                if r["discipline"] == discipline and r["status"] == "missing"
            ]
            for item in missing:
                findings.append(
                    {
                        "severity": "blocker",
                        "title": f"{item['name']}缺失/不完整",
                        "detail": f"{item['drawing_no']} {item['name']} 未达到演示完整清单；对应缺口：{item.get('gap')}。",
                    }
                )
            if not missing:
                findings.append(
                    {
                        "severity": "note",
                        "title": "演示校核通过",
                        "detail": "本专业演示清单未发现缺口；正式施工图仍需注册/专业工程师校审签字。",
                    }
                )
        blockers = [f for f in findings if f["severity"] == "blocker"]
        verdict = "rework" if blockers else "pass"
        if blockers:
            summary = f"发现 {len(blockers)} 项阻断性深度缺口，不能作为完整施工图提交。"
        else:
            summary = "演示规则校核通过；仅代表演示清单检查，不代表正式专业审查结论。"
        reviews.append(
            {
                "expert_code": code,
                "expert_name": expert_name,
                "discipline": discipline,
                "verdict": verdict,
                "summary": summary,
                "findings": findings,
            }
        )
    return reviews


# ---------------------------------------------------------------------------
# S2 工程算量
# ---------------------------------------------------------------------------

QUANTITY_RULES = [
    (
        "QTO-01",
        "土方开挖",
        "m³",
        "footprint*3.0*1.15",
        "按基底面积 × 3.0m 开挖深度 × 1.15 放坡系数",
        "建施-01 总平面图；结施-02 基础平面图",
    ),
    (
        "QTO-02",
        "现浇混凝土",
        "m³",
        "gfa*0.36",
        "按总建筑面积 × 0.36 m³/m² 综合指标",
        "结施-01/02/03/04；建筑各层平面图",
    ),
    (
        "QTO-03",
        "钢筋",
        "t",
        "gfa*0.060",
        "按总建筑面积 × 0.060 t/m² 综合指标",
        "结施-03/04/05；结构计算书",
    ),
    (
        "QTO-04",
        "模板",
        "m²",
        "gfa*2.60",
        "按总建筑面积 × 2.60 m²/m² 综合指标",
        "结施-02/03/04；建筑平面/剖面图",
    ),
    (
        "QTO-05",
        "砌体",
        "m³",
        "gfa*0.14",
        "按总建筑面积 × 0.14 m³/m² 综合指标",
        "建施-02/03/04/05",
    ),
    (
        "QTO-06",
        "门窗",
        "m²",
        "gfa*0.20",
        "按总建筑面积 × 0.20 m²/m² 综合指标",
        "建施-02/03/06 门窗表",
    ),
    (
        "QTO-07",
        "装饰工程",
        "m²",
        "gfa*1.55",
        "按总建筑面积 × 1.55 m²/m² 综合指标",
        "建施-07 装修表；各层平面图",
    ),
]

QUANTITY_CALC = {
    "QTO-01": lambda gfa, footprint: footprint * Decimal("3.0") * Decimal("1.15"),
    "QTO-02": lambda gfa, footprint: gfa * Decimal("0.36"),
    "QTO-03": lambda gfa, footprint: gfa * Decimal("0.060"),
    "QTO-04": lambda gfa, footprint: gfa * Decimal("2.60"),
    "QTO-05": lambda gfa, footprint: gfa * Decimal("0.14"),
    "QTO-06": lambda gfa, footprint: gfa * Decimal("0.20"),
    "QTO-07": lambda gfa, footprint: gfa * Decimal("1.55"),
}


def generate_quantities(
    scheme: dict[str, Any],
    drawings: dict[str, Any],
    version: int,
    standards: dict[str, dict[str, Any]],
    source_ref: dict[str, Any],
    feedback: str = "",
) -> dict[str, Any]:
    gfa = _dec(scheme.get("gfa") or 0)
    footprint = _dec(scheme.get("footprint_area") or 0)
    items: list[dict[str, Any]] = []
    for idx, (code, name, unit, formula, rule, refs) in enumerate(QUANTITY_RULES, start=1):
        quantity = _q(QUANTITY_CALC[code](gfa, footprint))
        items.append(
            {
                "no": str(idx),
                "code": code,
                "name": name,
                "unit": unit,
                "quantity": str(quantity),
                "formula": formula,
                "rule": rule,
                "drawing_refs": refs,
            }
        )
    data = {
        "demo": True,
        "warning": DEMO_WARNING,
        "version": version,
        "items": items,
        "rule_set": "演示算量规则 v0.1",
        "source_drawing": source_ref,
        "standard_refs": [_ref(standards, "STD-QTO-RULES")],
        "feedback_note": feedback or "无",
        "note": "清单量为演示规则推导，不代表真实工程量；正式算量需按批准施工图和计算规则复核。",
    }
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["序号", "清单编码", "项目名称", "单位", "工程量", "计算规则", "图纸引用"])
    for item in items:
        writer.writerow(
            [item["no"], item["code"], item["name"], item["unit"], item["quantity"], item["rule"], item["drawing_refs"]]
        )
    content = ("\ufeff" + buffer.getvalue()).encode("utf-8")
    return {
        "summary": f"工程量清单（演示）v{version}：{len(items)} 项，全部引用已批准施工图；详见 CSV。",
        "data": data,
        "file": {
            "name": f"工程量清单_v{version}.csv",
            "content": content,
            "media_type": "text/csv; charset=utf-8",
        },
    }


# ---------------------------------------------------------------------------
# S3 造价
# ---------------------------------------------------------------------------

DEMO_RATES = {
    "QTO-01": Decimal("38.50"),
    "QTO-02": Decimal("635.00"),
    "QTO-03": Decimal("5350.00"),
    "QTO-04": Decimal("58.00"),
    "QTO-05": Decimal("485.00"),
    "QTO-06": Decimal("560.00"),
    "QTO-07": Decimal("275.00"),
}


def generate_cost(
    quantities: dict[str, Any],
    version: int,
    standards: dict[str, dict[str, Any]],
    source_ref: dict[str, Any],
    feedback: str = "",
) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    subtotal = Decimal("0")
    for item in quantities.get("items", []):
        rate = DEMO_RATES.get(item["code"], Decimal("0"))
        quantity = _dec(item["quantity"])
        amount = _q(quantity * rate)
        subtotal += amount
        items.append(
            {
                "code": item["code"],
                "name": item["name"],
                "unit": item["unit"],
                "quantity": item["quantity"],
                "rate": str(rate),
                "amount": str(amount),
                "rate_basis": "演示综合单价，非正式定额/信息价",
            }
        )
    subtotal = _q(subtotal)
    measures = _q(subtotal * Decimal("0.06"))
    management = _q(subtotal * Decimal("0.04"))
    profit = _q((subtotal + measures + management) * Decimal("0.03"))
    fees = _q(subtotal * Decimal("0.02"))
    pretax = _q(subtotal + measures + management + profit + fees)
    tax = _q(pretax * Decimal("0.09"))
    total = _q(pretax + tax)
    summary_rows = [
        {"name": "分部分项工程费", "amount": str(subtotal), "basis": "清单量 × 演示综合单价"},
        {"name": "措施费", "amount": str(measures), "basis": "分部分项 × 6.00%（演示）"},
        {"name": "企业管理费", "amount": str(management), "basis": "分部分项 × 4.00%（演示）"},
        {"name": "利润", "amount": str(profit), "basis": "（分部分项+措施+管理）× 3.00%（演示）"},
        {"name": "规费", "amount": str(fees), "basis": "分部分项 × 2.00%（演示）"},
        {"name": "税前工程造价", "amount": str(pretax), "basis": "以上合计"},
        {"name": "增值税（演示）", "amount": str(tax), "basis": "税前 × 9.00%（演示）"},
        {"name": "含税造价", "amount": str(total), "basis": "税前 + 增值税"},
    ]
    data = {
        "demo": True,
        "warning": DEMO_WARNING,
        "version": version,
        "currency": "CNY",
        "billing_basis": "演示口径；不做结算；正式概算/预算口径与定额价格期待业务确认",
        "items": items,
        "summary": summary_rows,
        "total": str(total),
        "source_quantity": source_ref,
        "standard_refs": [_ref(standards, "STD-COST-BASIS")],
        "feedback_note": feedback or "无",
    }
    content = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    return {
        "summary": f"造价成果（演示）v{version}：含税造价 ¥{_money(total)}；量价可追溯、已确定性复算；不做结算。",
        "data": data,
        "file": {
            "name": f"造价成果_v{version}.json",
            "content": content,
            "media_type": "application/json",
        },
    }


# ---------------------------------------------------------------------------
# S4 文本
# ---------------------------------------------------------------------------


def _md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def generate_text(
    project: dict[str, Any],
    scheme: dict[str, Any],
    drawings: dict[str, Any],
    quantities: dict[str, Any],
    cost: dict[str, Any],
    version: int,
    template_ref: str,
    sources: dict[str, dict[str, Any]],
    feedback: str = "",
) -> dict[str, Any]:
    def source_line(key: str, label: str) -> str:
        s = sources.get(key, {})
        return (
            f"- {label}：v{s.get('version', '—')}，"
            f"SHA-256 `{str(s.get('sha256', ''))[:16]}…`，审批 `{s.get('approval_id', '—')}`"
        )

    lines: list[str] = []
    lines.append(f"# {project.get('name')} · 实施方案（演示稿 v{version}）")
    lines.append("")
    lines.append(f"> {DEMO_WARNING}")
    lines.append(">")
    lines.append(
        f"> 模板引用：`{template_ref}`。**真实实施方案模板尚未提供**；以下章节仅为演示用占位结构，"
        "不代表最终模板。所有数字只引用本项目中已批准的演示成果，不得作为工程依据。"
    )
    lines.append("")
    lines.append("## 1. 编制说明")
    lines.append("")
    lines.append(
        f"本文件由 V{_version()} 桌面/内网 MVP 的文本演示适配器生成，"
        "按“施工图 → 工程算量 → 造价 → 文本”的"
        "总调度主线，在各自人工闸门通过后自动取得输入。文本生成前已核对上游批准版本与哈希。"
    )
    if feedback:
        lines.append("")
        lines.append(f"上轮人工审核意见：{feedback}")
    lines.append("")
    lines.append("## 2. 工程概况")
    lines.append("")
    lines.append(f"- 项目名称：{project.get('name')}")
    lines.append(f"- 方案名称：{scheme.get('scheme_name') or '—'}")
    lines.append(f"- 设计团队：{scheme.get('design_org') or '—'}")
    lines.append(f"- 建筑层数：{scheme.get('floors')} 层")
    lines.append(f"- 建筑基底面积：{_q(_dec(scheme.get('footprint_area') or 0)):,.2f} m²")
    lines.append(f"- 总建筑面积：{_q(_dec(scheme.get('gfa') or 0)):,.2f} m²")
    lines.append(f"- 结构形式：{scheme.get('structure_type') or '—'}")
    lines.append(f"- 方案说明：{scheme.get('scheme_summary') or '—'}")
    lines.append("")
    lines.append("## 3. 设计依据与输入")
    lines.append("")
    lines.append("### 3.1 已批准上游成果")
    lines.append("")
    lines.append(source_line("S1_DWG", "施工图成果包"))
    lines.append(source_line("S2_QTO", "工程量成果"))
    lines.append(source_line("S3_COST", "造价成果"))
    lines.append("")
    lines.append("### 3.2 受保护要素")
    lines.append("")
    lines.append(
        "总图布局、门位、外部道路、河道、高压线等既定要素在施工图阶段只深化、不修改；"
        "如与方案不一致，流程应在 G-DWG 阻断，不得自动修正。"
    )
    lines.append("")
    lines.append("## 4. 施工图设计文件概况")
    lines.append("")
    lines.append(
        f"施工图成果包含 {len(drawings.get('drawing_register', []))} 项图纸/说明/计算书/表格，"
        "已通过 G-DWG 人工校审。演示清单如下（具体以批准版本为准）："
    )
    lines.append("")
    lines.append("| 专业 | 主要文件 |")
    lines.append("|---|---|")
    by_disc: dict[str, list[str]] = {}
    for item in drawings.get("drawing_register", []):
        by_disc.setdefault(item["discipline"], []).append(f"{item['drawing_no']} {item['name']}")
    for disc, labels in by_disc.items():
        lines.append(f"| {disc} | {'；'.join(labels)} |")
    lines.append("")
    lines.append("## 5. 工程算量成果")
    lines.append("")
    lines.append(
        f"算量规则：{quantities.get('rule_set')}。清单量为演示规则推导，正式工程须按批准施工图和"
        "算量规则重新计算、复核。"
    )
    lines.append("")
    lines.append("| 序号 | 项目 | 单位 | 工程量 | 计算规则 |")
    lines.append("|---|---|---|---:|---|")
    for item in quantities.get("items", []):
        lines.append(
            f"| {item['no']} | {_md_cell(item['name'])} | {item['unit']} | {item['quantity']} | {_md_cell(item['rule'])} |"
        )
    lines.append("")
    lines.append("## 6. 造价成果")
    lines.append("")
    lines.append(
        f"计价口径：{cost.get('billing_basis')}。以下为确定性复算汇总，币种 {cost.get('currency')}。"
    )
    lines.append("")
    lines.append("| 费用项 | 金额（元） | 依据 |")
    lines.append("|---|---:|---|")
    for row in cost.get("summary", []):
        lines.append(f"| {_md_cell(row['name'])} | {_money(_dec(row['amount']))} | {_md_cell(row['basis'])} |")
    lines.append("")
    lines.append(
        f"**含税造价（演示）：¥{_money(_dec(cost.get('total') or 0))}**。该金额不是正式概算/预算，"
        "不用于结算或合同价款。"
    )
    lines.append("")
    lines.append("## 7. 实施组织与进度建议（演示占位）")
    lines.append("")
    lines.append(
        "本章节为演示占位。正式模板（章节、字段、版式）由你提供后替换；当前只说明：施工图完成后，"
        "方可依据批准工程量与造价组织后续实施。"
    )
    lines.append("")
    lines.append("## 8. 质量、安全与风险控制（演示占位）")
    lines.append("")
    lines.append(
        "本演示稿不替代正式质量、安全、消防、环保等专项内容。受保护要素不得由 AI 修改；"
        "发现图纸、量、价不一致时应回退到对应阶段重新审核，不得在文本中自行“圆数”。"
    )
    lines.append("")
    lines.append("## 9. 未决事项与模板待补项")
    lines.append("")
    lines.append(f"- 实施方案正式模板未提供；当前引用 `{template_ref}` 为占位引用。")
    lines.append("- 正式定额、价格期、费用构成、税率与舍入规则尚未确认；当前采用演示费率。")
    lines.append("- 施工图目前由演示适配器生成；真实出图边界须由专业工程师与标准中心确定。")
    lines.append("- 效果图如启用，按启动卡决定纳入本包或单独交付。")
    lines.append("")
    lines.append("## 10. 版本与来源")
    lines.append("")
    lines.append(
        "本文件由 S4 文本步骤生成；只引用本项目已批准的施工图、工程量和造价版本。"
        "任何上游修改都会使本文件及后续包失效，需重新生成并重新审核。"
    )
    lines.append("")
    content = "\n".join(lines).encode("utf-8")
    data = {
        "demo": True,
        "warning": DEMO_WARNING,
        "version": version,
        "template_ref": template_ref,
        "template_pending": True,
        "sources": sources,
        "sections": [
            "编制说明",
            "工程概况",
            "设计依据与输入",
            "施工图设计文件概况",
            "工程算量成果",
            "造价成果",
            "实施组织与进度建议（演示占位）",
            "质量、安全与风险控制（演示占位）",
            "未决事项与模板待补项",
            "版本与来源",
        ],
        "feedback_note": feedback or "无",
        "total_cost": str(cost.get("total") or ""),
        "gfa": scheme.get("gfa"),
    }
    return {
        "summary": f"实施方案文本（演示）v{version}：10 章；只引用批准图纸/工程量/造价；真实模板待补。",
        "data": data,
        "file": {
            "name": f"实施方案_v{version}.md",
            "content": content,
            "media_type": "text/markdown; charset=utf-8",
        },
    }


# ---------------------------------------------------------------------------
# Effect branch
# ---------------------------------------------------------------------------


def generate_effect(
    scheme: dict[str, Any],
    version: int,
    source_ref: dict[str, Any],
    feedback: str = "",
) -> dict[str, Any]:
    floors = max(1, min(int(scheme.get("floors") or 6), 12))
    height = 50 + floors * 22
    top = 330 - height
    e = html.escape
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 760" role="img" aria-label="效果图候选（演示）">
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#0b2d4d"/><stop offset="1" stop-color="#6ea3c4"/>
    </linearGradient>
    <linearGradient id="glass" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#f0d6a7"/><stop offset="1" stop-color="#6e9fb9"/>
    </linearGradient>
  </defs>
  <rect width="1200" height="760" fill="url(#sky)"/>
  <rect x="0" y="560" width="1200" height="200" fill="#273e3b"/>
  <rect x="0" y="558" width="1200" height="10" fill="#a88a4f"/>
  <path d="M0 630H1200" stroke="#b6a173" stroke-width="3" opacity=".5"/>
  <text x="55" y="70" font-family="Microsoft YaHei, sans-serif" font-size="28" font-weight="700" fill="#fff7e6">效果图候选 · {e(str(scheme.get('scheme_name') or '方案'))}</text>
  <text x="55" y="101" font-family="Microsoft YaHei, sans-serif" font-size="15" fill="#c7deee">演示用示意效果 · 非正式渲染 · v{version} · 场景来源：G-DWG 已批准施工图</text>
  <rect x="285" y="{top}" width="600" height="{height}" fill="#d8d2c3" stroke="#263b4a" stroke-width="3"/>
  <rect x="315" y="{top + 26}" width="250" height="{height - 50}" fill="url(#glass)" stroke="#584b36" stroke-width="2"/>
  <rect x="590" y="{top + 26}" width="262" height="{height - 50}" fill="#1f3a50" stroke="#1c2f3f" stroke-width="2"/>
  <g stroke="#f1e3c1" stroke-width="2" opacity=".6">
    <path d="M315 {top + 95}H565M315 {top + 150}H565M315 {top + 205}H565M590 {top + 95}H852M590 {top + 150}H852M590 {top + 205}H852"/>
    <path d="M395 {top + 26}V{top + 230}M475 {top + 26}V{top + 230}M670 {top + 26}V{top + 230}M750 {top + 26}V{top + 230}"/>
  </g>
  <rect x="180" y="560" width="850" height="23" fill="#a79c86"/>
  <g fill="#1c3b2c">
    <ellipse cx="150" cy="565" rx="80" ry="34"/><ellipse cx="1020" cy="560" rx="95" ry="38"/><ellipse cx="105" cy="618" rx="115" ry="70"/>
    <ellipse cx="1090" cy="628" rx="130" ry="80"/>
  </g>
  <text x="55" y="724" font-family="Microsoft YaHei, sans-serif" font-size="13" fill="#d3dce1">演示适配器仅验证“效果图分支不阻塞主线”和场景溯源；真实 Blender/MCP 渲染链路待接。</text>
</svg>
"""
    data = {
        "demo": True,
        "warning": DEMO_WARNING,
        "version": version,
        "scene_source": source_ref,
        "renderer": "demo-inline-svg（非正式渲染）",
        "parameters": {"demo": True, "floors": floors},
        "feedback_note": feedback or "无",
    }
    return {
        "summary": f"效果图候选（演示）v{version}：从 G-DWG 已批准施工图场景生成；非正式渲染。",
        "data": data,
        "file": {
            "name": f"效果图候选_v{version}.svg",
            "content": svg.encode("utf-8"),
            "media_type": "image/svg+xml; charset=utf-8",
        },
    }


# ---------------------------------------------------------------------------
# S5 package
# ---------------------------------------------------------------------------


def generate_package(
    project: dict[str, Any],
    kickoff: dict[str, Any],
    version: int,
    effect_mode: str,
    included_artifacts: list[dict[str, Any]],
    separate_effect: dict[str, Any] | None,
    included_effect: dict[str, Any] | None,
) -> dict[str, Any]:
    manifest_artifacts: list[dict[str, Any]] = []
    zip_entries: list[tuple[str, bytes]] = []
    for art in included_artifacts:
        entry = {
            "step_key": art["step_key"],
            "title": art["title"],
            "artifact_id": art["id"],
            "version": art["version"],
            "file_name": art["file_name"],
            "sha256": art["sha256"],
            "approval": {
                "gate_code": art.get("gate_code"),
                "signer_name": art.get("signer_name"),
                "decided_at": art.get("decided_at"),
                "comment": art.get("comment") or "",
            },
        }
        manifest_artifacts.append(entry)
        zip_entries.append((f"{art['step_key']}_{art['file_name']}", art["content"]))

    effect_info: dict[str, Any] = {"mode": effect_mode}
    if effect_mode == "parallel_in_package":
        if not included_effect:
            raise ValueError("parallel_in_package 需要已批准效果图后才能打包")
        effect_info.update(
            {
                "inclusion": "included",
                "artifact_id": included_effect["id"],
                "version": included_effect["version"],
                "file_name": included_effect["file_name"],
                "sha256": included_effect["sha256"],
            }
        )
        manifest_artifacts.append(
            {
                "step_key": "ER_RENDER",
                "title": "效果图",
                "artifact_id": included_effect["id"],
                "version": included_effect["version"],
                "file_name": included_effect["file_name"],
                "sha256": included_effect["sha256"],
                "approval": {
                    "gate_code": "G-RENDER",
                    "signer_name": included_effect.get("signer_name"),
                    "decided_at": included_effect.get("decided_at"),
                },
            }
        )
        zip_entries.append((f"ER_RENDER_{included_effect['file_name']}", included_effect["content"]))
    elif effect_mode == "separate_deliverable":
        effect_info.update({"inclusion": "separate_deliverable", "reason": "按启动卡效果图单独交付，不并入主线成果包"})
        if separate_effect:
            effect_info.update(
                {
                    "separate_artifact_id": separate_effect["id"],
                    "separate_version": separate_effect["version"],
                    "separate_status": separate_effect["status"],
                }
            )
    else:
        effect_info.update({"inclusion": "disabled", "skipped": True, "reason": "启动卡未启用效果图"})

    from datetime import datetime, timezone

    manifest = {
        "package_type": "final_implementation_package.v1",
        "demo": True,
        "warning": DEMO_WARNING,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project": {"id": project["id"], "code": project["code"], "name": project["name"]},
        "template_ref": kickoff["template_ref"],
        "template_pending": True,
        "effect": effect_info,
        "artifacts": manifest_artifacts,
        "note": "仅包含已批准版本；最终签批在 G-FINAL。真实实施方案模板待提供。",
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    readme = (
        f"{project['name']} · 完整实施方案（演示包）v{version}\n"
        f"{DEMO_WARNING}\n"
        "包内文件按批准的上游步骤命名。manifest.json 记录版本、批准记录与文件哈希。\n"
        f"模板引用：{kickoff['template_ref']}（真实模板待提供）。\n"
    ).encode("utf-8")
    zip_entries.extend([("manifest.json", manifest_bytes), ("README.txt", readme)])
    zipped = _zip_bytes(zip_entries)
    summary = (
        f"完整实施方案包（演示）v{version}：{len(manifest_artifacts)} 项已批准成果；"
        f"效果图：{effect_info.get('inclusion')}；模板待提供。"
    )
    return {
        "summary": summary,
        "data": manifest,
        "file": {
            "name": f"完整实施方案_{project['code']}_v{version}.zip",
            "content": zipped,
            "media_type": "application/zip",
        },
    }
