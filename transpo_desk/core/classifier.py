"""core/classifier.py —— 交通运输规划与管理双轨分类、去噪与可解释本地打分器。

设计原则（借鉴 Rrrayy/job-desk）：
- 纯规则、可解释、零 LLM 依赖：每条分值都能追溯到 matched_tags；
- 强去噪：明确拦截实测踩坑的误命中（如 NCSS 搜索「规划」时返回的「财富规划师」）；
- 双轨并行：planning_soe（规划设计院/交投/轨交/央国企）与 smart_mobility（智慧交通/出行/物流/智驾）；
- 实习优先：在 intern_first=True 时显著提升日常/暑期实习权重。
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from transpo_desk.core.model import JobLead

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_PROFILE_PATH = ROOT_DIR / "config" / "profile.json"


def load_profile(path: Path | None = None) -> dict[str, Any]:
    target = path or DEFAULT_PROFILE_PATH
    with target.open("r", encoding="utf-8") as f:
        return json.load(f)


def detect_kind(title: str, jd: str = "", default_kind: str = "campus") -> str:
    """识别岗位类型：日常实习 / 暑期实习 / 实习 / 秋招 / 春招 / 校招 / 社招。"""
    t = str(title or "")
    j = str(jd or "")[:400]
    combined = f"{t} {j}"

    if re.search(r"暑期实习|暑假实习|summer\s*intern", t, re.I):
        return "summer_intern"
    if re.search(r"日常实习|长期实习|寒假实习", t, re.I):
        return "daily_intern"
    if re.search(r"暑期实习|暑假实习|summer\s*intern", combined, re.I):
        return "summer_intern"
    if re.search(r"日常实习|长期实习|寒假实习", combined, re.I):
        return "daily_intern"
    if re.search(r"实习|intern(?:ship)?|管培实习", t, re.I):
        return "intern"
    if re.search(r"秋招|秋季校招|秋季招聘|提前批", t, re.I):
        return "campus_autumn"
    if re.search(r"春招|春季校招|春季招聘|补录", t, re.I):
        return "campus_spring"
    if re.search(r"应届|校招|校园招聘|202[678]\s*届|2[678]\s*届|管培生", t, re.I):
        return "campus"
    if default_kind in {"daily_intern", "summer_intern", "intern", "campus_autumn", "campus_spring", "campus", "social"}:
        return default_kind
    return "campus"


def is_denied(title: str, profile: dict[str, Any]) -> bool:
    t = str(title or "").strip()
    if not t:
        return True
    for pat in profile.get("deny_title_patterns") or []:
        if pat and re.search(re.escape(str(pat)), t, re.I):
            return True
    return False


def is_domain_relevant(lead: JobLead, profile: dict[str, Any]) -> bool:
    """判断一条岗位是否与交通规划/智慧交通/出行/物流/智驾相关。"""
    if is_denied(lead.title, profile):
        return False
    # 明确排除泛互联网业务无关岗（避免“腾讯/美团”等大厂的非交通实习混入）
    if re.search(r"游戏|美术|原画|策划|主播|短视频|娱乐|影视|动漫|音乐|直播|客服|招聘实习|HR实习|行政实习|法务实习|财务实习|税务", lead.title, re.I):
        return False
    hay = f"{lead.title} {lead.jd[:600]}".lower()
    for kw in profile.get("core_domain_keywords") or []:
        if kw and str(kw).lower() in hay:
            return True
    # 若仅公司名命中垂类白名单（不含综合互联网大厂），允许其算法/数据/策略/产品/规划岗
    allow_cos = profile.get("allow_general_intern_companies") or []
    if any(co in lead.company for co in allow_cos):
        if re.search(r"算法|数据|策略|产品|仿真|运筹|优化|规划|地图|GIS|交通|物流|供应链|智驾|规控|研发", lead.title, re.I):
            return True
    return False


def classify_and_score(lead: JobLead, profile: dict[str, Any]) -> tuple[JobLead, bool]:
    """对岗位执行去噪、类型识别、双轨归类与可解释打分。

    返回 (updated_lead, kept)。kept=False 表示命中噪声规则被过滤。
    """
    if is_denied(lead.title, profile):
        return lead, False

    lead.kind = detect_kind(lead.title, lead.jd, default_kind=lead.kind)

    tracks_cfg = profile.get("tracks") or {}
    plan_cfg = tracks_cfg.get("planning_soe") or {}
    smart_cfg = tracks_cfg.get("smart_mobility") or {}

    title_lower = lead.title.lower()
    company_lower = lead.company.lower()
    jd_lower = lead.jd[:1200].lower()

    plan_hits: list[str] = []
    smart_hits: list[str] = []
    plan_pts = 0
    smart_pts = 0

    for kw in plan_cfg.get("keywords") or []:
        k = str(kw).lower()
        if not k:
            continue
        if k in title_lower:
            plan_pts += 12
            if kw not in plan_hits:
                plan_hits.append(str(kw))
        elif k in company_lower:
            plan_pts += 8
            if kw not in plan_hits:
                plan_hits.append(str(kw))
        elif k in jd_lower:
            plan_pts += 4
            if kw not in plan_hits:
                plan_hits.append(str(kw))

    soe_props = set(plan_cfg.get("org_properties") or [])
    if lead.org_property and lead.org_property in soe_props:
        plan_pts += 10
        plan_hits.append(lead.org_property)

    for kw in smart_cfg.get("keywords") or []:
        k = str(kw).lower()
        if not k:
            continue
        if k in title_lower:
            smart_pts += 12
            if kw not in smart_hits:
                smart_hits.append(str(kw))
        elif k in company_lower:
            smart_pts += 6
            if kw not in smart_hits:
                smart_hits.append(str(kw))
        elif k in jd_lower:
            smart_pts += 4
            if kw not in smart_hits:
                smart_hits.append(str(kw))

    # 如果抓取源已经指定了赛道且关键词分值持平，优先保留来源赛道倾向
    if plan_pts == 0 and smart_pts == 0:
        if lead.track not in {"planning_soe", "smart_mobility"}:
            lead.track = "general"
    elif plan_pts > smart_pts:
        lead.track = "planning_soe"
    elif smart_pts > plan_pts:
        lead.track = "smart_mobility"
    elif lead.track not in {"planning_soe", "smart_mobility"}:
        lead.track = "planning_soe" if plan_hits else "smart_mobility"

    tags: list[str] = []
    score = 20

    # 1. 专业匹配分（最高 40 分）
    domain_pts = min(40, max(plan_pts, smart_pts))
    score += domain_pts
    top_hits = (plan_hits if lead.track == "planning_soe" else smart_hits)[:4]
    tags.extend(top_hits)

    # 2. 实习优先加权（最高 22 分）
    intern_first = bool(profile.get("intern_first", True))
    if lead.kind == "summer_intern":
        score += 22 if intern_first else 12
        tags.append("暑期实习")
    elif lead.kind == "daily_intern":
        score += 20 if intern_first else 10
        tags.append("日常实习")
    elif lead.kind == "intern":
        score += 18 if intern_first else 8
        tags.append("实习")
    elif lead.kind in {"campus_autumn", "campus_spring"}:
        score += 8 if intern_first else 16
        tags.append("秋招" if lead.kind == "campus_autumn" else "春招")
    elif lead.kind == "campus":
        score += 6 if intern_first else 14

    # 3. 偏好城市加权（最高 12 分）
    matched_city = ""
    for city in profile.get("preferred_cities") or []:
        if city and city in lead.city:
            matched_city = str(city)
            break
    if matched_city:
        score += 12 if matched_city in {"南京", "上海", "苏州", "杭州"} else 9
        tags.append(f"城市:{matched_city}")

    # 4. 单位含金量 / 权威官方通道（最高 10 分）
    if lead.org_property in soe_props:
        score += 6
    if lead.source_id in {"ncss", "manual"}:
        score += 4
        if lead.source_id == "ncss":
            tags.append("官方24365")
    elif lead.source_id in {"moka", "meituan", "tencent", "beisen"}:
        score += 4
        tags.append("官网直连")

    # 5. 有 JD 正文加分
    if len(lead.jd) >= 60:
        score += 4

    # 去重 tags 并保持顺序
    seen: set[str] = set()
    uniq_tags: list[str] = []
    for tg in tags:
        if tg and tg not in seen:
            seen.add(tg)
            uniq_tags.append(tg)

    lead.score = max(0, min(100, score))
    lead.matched_tags = uniq_tags[:8]
    return lead, True
