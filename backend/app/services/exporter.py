from __future__ import annotations

import html
from typing import Any


def render_markdown_report(
    *,
    session_meta: dict[str, Any],
    snapshot: dict[str, Any],
    subagent_runs: list[dict[str, Any]],
    debate_rounds: list[dict[str, Any]],
    verdict: dict[str, Any],
) -> str:
    fs = snapshot.get("fact_sheet", {})
    horizon_label = "未来一周 (1W)" if session_meta.get("horizon") == "1w" else "未来一个月 (1M)"
    title = f"{fs.get('stock_name', '')} ({fs.get('symbol', '')}) · {horizon_label}涨跌研判报告"

    lines = [
        f"# {title}",
        "",
        f"> **快照编号**：`{snapshot.get('snapshot_id', '')}` ｜ **数据时间**：`{fs.get('fetched_at', '')}` ｜ **复权口径**：`前复权 (qfq)`",
        f"> **原始需求**：{session_meta.get('query', '')}",
        "",
        "---",
        "",
        "## 一、终审裁决结论",
        "",
        f"- **涨跌方向判断**：**{verdict.get('direction_rating', '中性震荡')}**（置信度：{verdict.get('confidence', '中等')}）",
        f"- **当前基准价格**：`{fs.get('latest_price', 0):.2f} 元`（当日涨跌 `{fs.get('change_pct', 0):+.2f}%`）",
        f"- **关键观察区间**：前复权支撑位 `{verdict.get('support_level') or 'N/A'} 元` ｜ 前复权阻力位 `{verdict.get('resistance_level') or 'N/A'} 元`",
        "",
        f"**综合裁决摘要**：{verdict.get('executive_summary', '')}",
        "",
        "### 核心支持依据（看涨侧）",
    ]

    for bf in verdict.get("bull_factors") or []:
        cites = " ".join([f"`[{c}]`" for c in bf.get("evidence_ids", [])])
        lines.append(f"- {bf.get('point', '')} {cites}")

    lines.extend(["", "### 核心限制与风险因素（看跌侧）"])
    for rf in verdict.get("bear_factors") or []:
        cites = " ".join([f"`[{c}]`" for c in rf.get("evidence_ids", [])])
        lines.append(f"- {rf.get('point', '')} {cites}")

    inv = verdict.get("invalidation_conditions") or []
    if inv:
        lines.extend(["", "### 逻辑证伪条件（失效边界）"])
        for cond in inv:
            lines.append(f"- {cond}")

    lines.extend(["", "---", "", "## 二、专业子 Agent 独立分析摘要", ""])
    latest_by_agent: dict[str, dict[str, Any]] = {}
    for run in subagent_runs:
        latest_by_agent[run["agent_id"]] = run

    for run in latest_by_agent.values():
        rep = run.get("report", {})
        cites = ", ".join(rep.get("cited_evidence_ids", []))
        lines.append(f"### {run.get('agent_name')}（立场：{rep.get('stance', '中性')} ｜ 证据：{cites}）")
        lines.append(f"- **核心发现**：{rep.get('core_finding', '')}")
        lines.append(f"- **专业论证**：{rep.get('detailed_analysis', '')}")
        if rep.get("risk_notes"):
            lines.append(f"- **本维风险**：{rep.get('risk_notes', '')}")
        lines.append("")

    lines.extend(["---", "", "## 三、看涨 ⇄ 看跌多轮交互辩论纪要", ""])
    for turn in debate_rounds:
        role_label = "看涨 Agent" if turn.get("speaker") == "bull" else "看跌 Agent"
        cites = ", ".join(turn.get("cited_evidence_ids", []))
        lines.append(f"### 第 {turn.get('round_no')} 轮 · {role_label}：{turn.get('stance_title', '')} `[{cites}]`")
        lines.append(turn.get("argument_text", ""))
        for rp in turn.get("rebuttal_points") or []:
            lines.append(f"  - 交锋回应：{rp}")
        lines.append("")

    lines.extend(["---", "", "## 四、统一数据证据快照溯源表", ""])
    for ev in snapshot.get("evidences") or []:
        lines.append(
            f"- **`[{ev.get('evidence_id')}]` {ev.get('title')}**（信源：{ev.get('source')} ｜ 时间：{ev.get('captured_at')}）"
        )
        lines.append(f"  - {ev.get('summary')}")

    lines.extend(
        [
            "",
            "---",
            f"*{verdict.get('risk_warning', '本报告仅供投研技术参考，不构成任何投资建议。')}*",
        ]
    )
    return "\n".join(lines)


def render_standalone_html_report(title: str, markdown_text: str, detail: dict[str, Any]) -> str:
    verdict = detail.get("verdict") or {}
    fs = (detail.get("snapshot") or {}).get("fact_sheet") or {}
    esc = lambda s: html.escape(str(s or ""))

    bull_html = "".join(
        f"<li>{esc(f.get('point'))} <span class='cite'>{esc(','.join(f.get('evidence_ids', [])))}</span></li>"
        for f in (verdict.get("bull_factors") or [])
    )
    bear_html = "".join(
        f"<li>{esc(f.get('point'))} <span class='cite'>{esc(','.join(f.get('evidence_ids', [])))}</span></li>"
        for f in (verdict.get("bear_factors") or [])
    )
    ev_html = "".join(
        f"<div class='ev'><b>[{esc(e.get('evidence_id'))}] {esc(e.get('title'))}</b>"
        f"<small>{esc(e.get('source'))} · {esc(e.get('captured_at'))}</small>"
        f"<p>{esc(e.get('summary'))}</p></div>"
        for e in ((detail.get("snapshot") or {}).get("evidences") or [])
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>{esc(title)}</title>
<style>
  body {{ font: 14px/1.75 -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif; color: #1f242b; background: #f6f7f9; margin: 0; padding: 36px 16px; }}
  .wrap {{ max-width: 860px; margin: 0 auto; background: #fff; border: 1px solid #e6eaef; border-radius: 14px; padding: 36px 40px; }}
  .eyebrow {{ font-size: 11px; letter-spacing: 1.4px; color: #176b60; font-weight: 700; }}
  h1 {{ font-size: 26px; margin: 6px 0 8px; letter-spacing: -0.5px; }}
  .meta {{ color: #76808d; font-size: 12px; padding-bottom: 18px; border-bottom: 1px solid #e6eaef; }}
  .verdict-box {{ background: #eaf5f1; border-radius: 12px; padding: 18px 22px; margin: 22px 0; }}
  .verdict-box strong {{ font-size: 22px; color: #176b60; }}
  .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin: 20px 0; }}
  .col {{ border: 1px solid #e6eaef; border-radius: 10px; padding: 16px; }}
  h2 {{ font-size: 16px; margin: 26px 0 12px; }}
  h3 {{ font-size: 13.5px; margin: 0 0 10px; }}
  ul {{ padding-left: 18px; margin: 0; }}
  li {{ margin-bottom: 7px; font-size: 13px; color: #47525e; }}
  .cite {{ background: #eaf5f1; color: #176b60; padding: 1px 6px; border-radius: 4px; font-size: 11px; }}
  .ev {{ padding: 12px 0; border-bottom: 1px solid #edf0f3; }}
  .ev small {{ display: block; color: #7c8490; font-size: 11.5px; }}
  .ev p {{ margin: 4px 0 0; font-size: 13px; color: #4f5965; }}
  pre {{ white-space: pre-wrap; background: #f8fafb; border: 1px solid #e6eaef; padding: 16px; border-radius: 10px; font-size: 12.5px; }}
</style>
</head>
<body>
  <div class="wrap">
    <div class="eyebrow">SIGNAL · MULTI-AGENT RESEARCH REPORT</div>
    <h1>{esc(title)}</h1>
    <div class="meta">现价 {esc(fs.get('latest_price'))} 元 ({esc(fs.get('change_pct'))}%) · 前复权口径 · 采集时间 {esc(fs.get('fetched_at'))}</div>
    <div class="verdict-box">
      <div>终审判断：<strong>{esc(verdict.get('direction_rating'))}</strong>（置信度：{esc(verdict.get('confidence'))}）</div>
      <p style="margin:8px 0 0; color:#35404a;">{esc(verdict.get('executive_summary'))}</p>
      <div style="margin-top:10px; font-size:12px; color:#5a6572;">
        前复权支撑参考：{esc(verdict.get('support_level'))} 元 ｜ 前复权阻力参考：{esc(verdict.get('resistance_level'))} 元
      </div>
    </div>
    <div class="grid">
      <div class="col"><h3 style="color:#176b60;">核心支持因素</h3><ul>{bull_html}</ul></div>
      <div class="col"><h3 style="color:#ae5b52;">限制与风险因素</h3><ul>{bear_html}</ul></div>
    </div>
    <h2>统一数据快照与证据溯源</h2>
    {ev_html}
    <h2>完整纪要（Markdown 原文）</h2>
    <pre>{esc(markdown_text)}</pre>
  </div>
</body>
</html>"""
