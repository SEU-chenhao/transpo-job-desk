"""core/importer.py —— 随手收录解析器（TSV / CSV / JSON + 公众号/东大就业网非结构化文本）。

目的：不硬刚微信/BOSS/学校统一身份认证反爬，用 10 秒粘贴把靠谱公告结构化入库。
可选支持 OpenAI 兼容 LLM 接口增强解析（仅当用户配置 LLM_API_KEY 且显式启用时调用）。
"""

from __future__ import annotations

import csv
from datetime import date
import io
import json
import os
import re
from typing import Any
import urllib.request

from transpo_desk.core.classifier import classify_and_score, detect_kind
from transpo_desk.core.model import JobLead, make_lead_key, safe_http_url

_HEADER_MAP: dict[str, str] = {
    "公司": "company",
    "单位": "company",
    "企业": "company",
    "公司名称": "company",
    "单位名称": "company",
    "company": "company",
    "employer": "company",
    "岗位": "title",
    "职位": "title",
    "岗位名称": "title",
    "职位名称": "title",
    "标题": "title",
    "title": "title",
    "role": "title",
    "position": "title",
    "城市": "city",
    "地点": "city",
    "工作地点": "city",
    "city": "city",
    "location": "city",
    "薪资": "salary",
    "待遇": "salary",
    "salary": "salary",
    "链接": "url",
    "网址": "url",
    "投递链接": "url",
    "原链接": "url",
    "url": "url",
    "link": "url",
    "截止": "deadline",
    "截止日期": "deadline",
    "网申截止": "deadline",
    "ddl": "deadline",
    "deadline": "deadline",
    "类型": "kind",
    "招聘类型": "kind",
    "kind": "kind",
    "type": "kind",
    "性质": "org_property",
    "单位性质": "org_property",
    "描述": "jd",
    "要求": "jd",
    "jd": "jd",
    "description": "jd",
    "备注": "jd",
}

_KNOWN_CITIES = (
    "南京", "上海", "苏州", "杭州", "无锡", "常州", "南通", "合肥", "北京",
    "深圳", "广州", "武汉", "成都", "重庆", "西安", "天津", "长沙", "郑州",
    "青岛", "济南", "厦门", "福州", "宁波", "大连", "沈阳", "哈尔滨", "昆明",
    "贵阳", "南昌", "太原", "石家庄", "全国", "多地",
)

_KIND_MAP = {
    "日常实习": "daily_intern",
    "暑期实习": "summer_intern",
    "实习": "intern",
    "实习生": "intern",
    "秋招": "campus_autumn",
    "秋季校招": "campus_autumn",
    "春招": "campus_spring",
    "春季校招": "campus_spring",
    "校招": "campus",
    "社招": "social",
}


def _normalize_deadline(text: str, today: date | None = None) -> str:
    ref = today or date.today()
    s = str(text or "")
    # YYYY-MM-DD / YYYY/MM/DD / YYYY.MM.DD / YYYY年MM月DD日
    m = re.search(r"(20\d{2})\s*[-/\.年]\s*(\d{1,2})\s*[-/\.月]\s*(\d{1,2})\s*日?", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            pass
    # MM月DD日（无年份）
    m2 = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", s)
    if m2:
        month, day = int(m2.group(1)), int(m2.group(2))
        year = ref.year
        try:
            cand = date(year, month, day)
            if (ref - cand).days > 180:
                cand = date(year + 1, month, day)
            return cand.isoformat()
        except ValueError:
            pass
    return ""


def _build_lead(row: dict[str, Any], profile: dict[str, Any], source_label: str = "随手收录") -> JobLead | None:
    company = str(row.get("company") or "").strip()
    title = str(row.get("title") or "").strip()
    if not company and not title:
        return None
    if not company:
        company = "未知单位"
    if not title:
        title = "招聘岗位（待补充）"
    city = str(row.get("city") or "").strip()
    url = safe_http_url(str(row.get("url") or ""))
    raw_kind = str(row.get("kind") or "").strip()
    kind = _KIND_MAP.get(raw_kind, raw_kind if raw_kind in _KIND_MAP.values() else "")
    jd = str(row.get("jd") or "").strip()
    if not kind:
        kind = detect_kind(title, jd, default_kind="intern")
    deadline = _normalize_deadline(str(row.get("deadline") or ""))
    lead = JobLead(
        key=make_lead_key("manual", company, title, city),
        source_id="manual",
        source_label=source_label,
        company=company,
        title=title,
        city=city,
        salary=str(row.get("salary") or "").strip(),
        url=url,
        channel="随手收录",
        kind=kind,
        org_property=str(row.get("org_property") or "").strip(),
        posted_at=date.today().isoformat(),
        deadline=deadline,
        jd=jd,
    )
    lead, _ = classify_and_score(lead, profile)
    return lead


def parse_json_text(raw: str, profile: dict[str, Any]) -> list[JobLead]:
    data = json.loads(raw)
    rows = data if isinstance(data, list) else (data.get("jobs") if isinstance(data, dict) else [])
    if not isinstance(rows, list):
        raise ValueError("JSON 需为数组或包含 jobs 数组的对象")
    out: list[JobLead] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        mapped: dict[str, Any] = {}
        for k, v in item.items():
            norm_k = _HEADER_MAP.get(str(k).strip().lower(), str(k).strip().lower())
            mapped[norm_k] = v
        lead = _build_lead(mapped, profile, source_label="JSON 导入")
        if lead:
            out.append(lead)
    return out


def parse_tabular_text(raw: str, profile: dict[str, Any]) -> list[JobLead]:
    text = raw.strip()
    if not text:
        return []
    first_line = text.splitlines()[0]
    delimiter = "\t" if "\t" in first_line else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = list(reader)
    if len(rows) < 2:
        return []
    headers = [_HEADER_MAP.get(h.strip().lower(), "") for h in rows[0]]
    if "company" not in headers and "title" not in headers:
        return []
    out: list[JobLead] = []
    for r in rows[1:]:
        mapped: dict[str, Any] = {}
        for idx, val in enumerate(r):
            if idx < len(headers) and headers[idx]:
                mapped[headers[idx]] = val.strip()
        lead = _build_lead(mapped, profile, source_label="表格导入")
        if lead:
            out.append(lead)
    return out


def parse_notice_text(raw: str, profile: dict[str, Any], *, today: date | None = None) -> list[JobLead]:
    """从微信公众号/东大就业网/群消息的纯文本中提取结构化岗位。"""
    text = raw.strip()
    if not text:
        return []

    url_match = re.search(r"https?://[^\s<>\"'）)】\]]+", text)
    url = safe_http_url(url_match.group(0).rstrip(".,;，。；")) if url_match else ""

    company = ""
    title = ""
    city = ""
    deadline = ""
    salary = ""

    # 1. 显式键值行提取
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        m_co = re.match(r"^(?:单位|公司|企业|招聘单位)[：:]\s*(.+)$", s)
        if m_co and not company:
            company = m_co.group(1).strip()
            continue
        m_ti = re.match(r"^(?:岗位|职位|招聘岗位|方向)[：:]\s*(.+)$", s)
        if m_ti and not title:
            title = m_ti.group(1).strip()
            continue
        m_ci = re.match(r"^(?:城市|地点|工作地点|工作城市)[：:]\s*(.+)$", s)
        if m_ci and not city:
            city = m_ci.group(1).strip()
            continue
        m_sa = re.match(r"^(?:薪资|待遇|补贴|实习补贴)[：:]\s*(.+)$", s)
        if m_sa and not salary:
            salary = m_sa.group(1).strip()
            continue
        if any(k in s for k in ("截止", "DDL", "ddl", "报名时间", "投递时间")) and not deadline:
            deadline = _normalize_deadline(s, today=today)

    # 2. 若未抽到公司/标题，尝试首行启发式切分
    first_non_empty = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if not company:
        m_head = re.search(r"【([^】]{2,30})】\s*(.+)?", first_non_empty)
        if m_head:
            cand_a, cand_b = m_head.group(1).strip(), (m_head.group(2) or "").strip()
            if any(w in cand_a for w in ("招聘", "实习", "秋招", "春招", "校招", "急聘")) and cand_b:
                m_split = re.split(r"202[678]|暑期|日常|实习|秋招|春招|校招|招聘", cand_b, maxsplit=1)
                company = m_split[0].strip(" -—|｜·") or cand_b[:20]
                if not title:
                    title = cand_b
            else:
                company = cand_a
                if not title and cand_b:
                    title = cand_b
    if not company:
        m_org = re.search(
            r"([\u4e00-\u9fa5A-Za-z0-9]{2,18}(?:设计院|规划院|规划设计研究院|研究院|交科|交控|交投|地铁|集团|科技|汽车|物流|出行|咨询|中心))",
            text,
        )
        company = m_org.group(1) if m_org else "待确认单位"
    if not title:
        title = first_non_empty[:60] if first_non_empty else "招聘公告"

    # 3. 城市兜底
    if not city:
        found = [c for c in _KNOWN_CITIES if c in text]
        if found:
            city = "/".join(found[:3])

    # 4. 截止日期兜底
    if not deadline:
        for m in re.finditer(r"(?:截止|至|DDL|ddl)[^。\n]{0,20}", text, re.I):
            cand = _normalize_deadline(m.group(0), today=today)
            if cand:
                deadline = cand
                break

    # 5. 薪资兜底
    if not salary:
        m_pay = re.search(r"(\d{2,4}\s*[-~至]\s*\d{2,4}\s*元?\s*/\s*天|\d{1,2}\s*[-~]\s*\d{1,2}\s*[kK]\s*/?\s*月?)", text)
        if m_pay:
            salary = m_pay.group(1)

    lead = _build_lead(
        {
            "company": company,
            "title": title,
            "city": city,
            "salary": salary,
            "url": url,
            "deadline": deadline,
            "jd": text[:2000],
        },
        profile,
        source_label="公告粘贴",
    )
    return [lead] if lead else []


def _try_llm_parse(raw: str, profile: dict[str, Any]) -> list[JobLead]:
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    api_base = os.environ.get("LLM_API_BASE", "").strip().rstrip("/")
    model = os.environ.get("LLM_MODEL", "").strip()
    if not (api_key and api_base and model):
        return []
    prompt = (
        "请从以下招聘公告文本中提取岗位 JSON 数组。每个对象包含字段："
        "company, title, city, salary, url, deadline(YYYY-MM-DD或空), kind(daily_intern/summer_intern/intern/campus_autumn/campus_spring/campus), jd。"
        "只输出合法 JSON 数组，不要多余解释。\n\n原文：\n" + raw[:4000]
    )
    body = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{api_base}/chat/completions",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8", "ignore"))
    content = data["choices"][0]["message"]["content"].strip()
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.I)
    return parse_json_text(content, profile)


def smart_import(
    raw: str,
    profile: dict[str, Any],
    *,
    use_llm: bool = False,
) -> list[JobLead]:
    """自动识别输入格式（JSON / TSV / CSV / 纯文本公告）并返回标准化 JobLead 列表。"""
    text = str(raw or "").strip()
    if not text:
        return []

    if text.startswith("[") or text.startswith("{"):
        try:
            leads = parse_json_text(text, profile)
            if leads:
                return leads
        except (json.JSONDecodeError, ValueError):
            pass

    leads = parse_tabular_text(text, profile)
    if leads:
        return leads

    if use_llm:
        try:
            llm_leads = _try_llm_parse(text, profile)
            if llm_leads:
                return llm_leads
        except Exception:
            pass

    return parse_notice_text(text, profile)
