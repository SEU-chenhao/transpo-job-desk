"""core/digest.py —— 生成适合手机推送与终端阅读的每日招聘简报（Markdown）。"""

from __future__ import annotations

from datetime import date
import os
from typing import Any

from transpo_desk.core.model import CAMPUS_KINDS, INTERN_KINDS, KIND_LABELS, TRACK_LABELS, safe_http_url


def _format_lead_line(lead: dict[str, Any], idx: int) -> str:
    kind = KIND_LABELS.get(lead.get("kind", ""), lead.get("kind", ""))
    company = lead.get("company") or "未知单位"
    title = lead.get("title") or "未命名岗位"
    city = lead.get("city") or "地点未注明"
    score = lead.get("score", 0)
    url = lead.get("url") or ""
    ddl = lead.get("deadline") or ""
    ddl_part = f" · DDL `{ddl}`" if ddl else ""
    if url:
        return f"{idx}. **[{kind}] {company} — [{title}]({url})**（{city} · {score}分{ddl_part}）"
    return f"{idx}. **[{kind}] {company} — {title}**（{city} · {score}分{ddl_part}）"


def build_daily_digest(
    leads: list[dict[str, Any]],
    *,
    new_keys: set[str] | None = None,
    apps: dict[str, dict[str, Any]] | None = None,
    health_summary: list[dict[str, Any]] | None = None,
    profile: dict[str, Any] | None = None,
    today: date | None = None,
    site_url: str = "",
) -> tuple[str, str]:
    """生成 (title, markdown_body)。"""
    ref_today = today or date.today()
    cfg = (profile or {}).get("digest") or {}
    max_intern = int(cfg.get("max_intern_per_track") or 15)
    max_campus = int(cfg.get("max_campus_total") or 12)
    resolved_site_url = safe_http_url(site_url or os.environ.get("SITE_URL", ""))

    pool = [x for x in leads if new_keys is None or x.get("key") in new_keys]
    pool.sort(key=lambda x: int(x.get("score") or 0), reverse=True)

    interns = [x for x in pool if x.get("kind") in INTERN_KINDS]
    campus = [x for x in pool if x.get("kind") in CAMPUS_KINDS]

    plan_interns = [x for x in interns if x.get("track") == "planning_soe"]
    smart_interns = [x for x in interns if x.get("track") != "planning_soe"]

    school = (profile or {}).get("school") or "东南大学"
    title_str = f"🚦 交通求职雷达 · {ref_today.isoformat()}（新增 {len(pool)} / 实习 {len(interns)}）"

    lines: list[str] = [
        f"# {title_str}",
        "",
        f"> {school} · 交通运输规划与管理双轨追踪 ｜ 今日新发现 **{len(pool)}** 条，其中实习 **{len(interns)}** 条、校招 **{len(campus)}** 条。",
    ]
    if resolved_site_url:
        lines.append(f"> 🌐 在线完整榜单：[打开网页工作台]({resolved_site_url})")
    lines.append("")

    # 1. 规划设计 / 央国企实习
    lines.append(f"## 1. 规划设计 / 央国企 · 实习（{len(plan_interns)}）")
    if plan_interns:
        for i, item in enumerate(plan_interns[:max_intern], start=1):
            lines.append(_format_lead_line(item, i))
        if len(plan_interns) > max_intern:
            lines.append(f"- *其余 {len(plan_interns) - max_intern} 条请在本地工作台查看*")
    else:
        lines.append("- 今日暂无新增。")
    lines.append("")

    # 2. 智慧交通 / 出行 / 物流 / 智驾实习
    lines.append(f"## 2. 智慧交通 / 出行 / 物流 / 智驾 · 实习（{len(smart_interns)}）")
    if smart_interns:
        for i, item in enumerate(smart_interns[:max_intern], start=1):
            lines.append(_format_lead_line(item, i))
        if len(smart_interns) > max_intern:
            lines.append(f"- *其余 {len(smart_interns) - max_intern} 条请在本地工作台查看*")
    else:
        lines.append("- 今日暂无新增。")
    lines.append("")

    # 3. 秋招 / 春招新增摘要
    lines.append(f"## 3. 校招（秋招/春招）新增（{len(campus)}）")
    if campus:
        for i, item in enumerate(campus[:max_campus], start=1):
            track_lbl = TRACK_LABELS.get(item.get("track", "general"), "")
            line = _format_lead_line(item, i)
            lines.append(f"{line} · {track_lbl}" if track_lbl else line)
        if len(campus) > max_campus:
            lines.append(f"- *其余 {len(campus) - max_campus} 条请在本地工作台查看*")
    else:
        lines.append("- 今日暂无新增。")
    lines.append("")

    # 4. 本地投递台账提醒（DDL & 沉默岗位）
    if apps:
        urgent = [a for a in apps.values() if a.get("is_ddl_urgent") or a.get("is_ddl_overdue")]
        silent = [a for a in apps.values() if a.get("is_silent")]
        if urgent or silent:
            lines.append("## 4. 个人投递提醒")
            for a in sorted(urgent, key=lambda x: x.get("days_until_deadline") or 0):
                dleft = a.get("days_until_deadline")
                tag = f"已逾期 {abs(dleft)} 天" if (dleft is not None and dleft < 0) else f"剩余 {dleft} 天"
                lines.append(f"- ⏰ **DDL {tag}**：{a.get('company')} · {a.get('title')}（{a.get('deadline')}）")
            for a in sorted(silent, key=lambda x: x.get("days_since_update") or 0, reverse=True):
                lines.append(
                    f"- 💤 **沉默 {a.get('days_since_update')} 天**：{a.get('company')} · {a.get('title')}（当前：{a.get('stage_label')}）"
                )
            lines.append("")

    # 5. 数据源健康状态
    if health_summary:
        lines.append("## 5. 数据源健康状态")
        for s in health_summary:
            icon = "✅" if s.get("ok") else "❌"
            fails = int(s.get("consecutive_failures") or 0)
            warn = f"（**连续失败 {fails} 次，请排查接口**）" if fails >= 2 else ""
            err = f" — {s.get('error')}" if (not s.get("ok") and s.get("error")) else ""
            lines.append(f"- {icon} `{s.get('id')}` {s.get('label', '')}：{s.get('count', 0)} 条{warn}{err}")
        lines.append("")

    lines.append("---")
    lines.append("*本简报由开源项目 [transpo-job-desk] 生成，仅包含公开招聘信息与官方原链接。*")
    return title_str, "\n".join(lines)
