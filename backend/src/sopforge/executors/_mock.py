"""Offline editorial and estimating rules used by the deterministic provider."""

from __future__ import annotations

import re
from typing import Any


def _label(text: str, label: str) -> str:
    match = re.search(rf"(?:{label})\s*[:：]\s*([^\n，。；]+)", text)
    return match[1].strip() if match else ""


def _paragraphs(text: str) -> list[str]:
    parts = [p.strip(" #\t-。") for p in re.split(r"[\r\n。；]+", text)]
    return list(dict.fromkeys(p for p in parts if p))


def _content(kind: str, prompt: str, data: dict) -> dict:
    topic = data.get("topic") or _label(prompt, "主题|标题") or prompt.splitlines()[0][:48]
    audience = data.get("audience") or "一线业务负责人"
    cta = data.get("cta") or f"你在做{topic}时，哪一步花的时间最长？"
    source = data.get("source_text") or data.get("material") or prompt.split("素材：")[-1]
    notes = data.get("insights") or _paragraphs(source)[:5] or [topic]
    lead = notes[0]
    takeaway = notes[-1]
    if kind == "extract_insights":
        return {"topic": topic, "audience": audience, "insights": notes, "cta": cta}
    if kind == "draft_wechat":
        body = [f"做{topic}时，{audience}经常遇到这样的情况。{lead}。"]
        body.extend(f"{point}。" for point in notes[1:])
        body.append("下一轮可以先选一个小样本，记下调整前后的投入与结果，再决定是否扩大。")
        return {
            "title": f"{topic}，从一次小范围试验说起",
            "summary": f"给{audience}的实践笔记。{takeaway}。",
            "body": "\n\n".join(body),
            "cta": cta,
        }
    if kind == "draft_xhs":
        points = "\n".join(f"{i}. {note}" for i, note in enumerate(notes, 1))
        return {
            "title": f"{topic}｜实操清单",
            "body": f"给{audience}的 {len(notes)} 条复盘清单。\n{points}\n\n{cta}",
            "tags": [f"#{topic.replace(' ', '')}", f"#{audience}", "#实战复盘"],
        }
    if kind == "draft_short_video":
        shots = [("正面近景，字幕点题", f"{topic}，你会先改哪一步？")]
        for index, note in enumerate(notes, 1):
            clauses = re.split(r"[，、,]", note)
            caption = next((c for c in clauses if re.search(r"\d", c)), clauses[0])
            shots.append((f"特写 {index}，标出「{caption}」", note))
        shots.append(("回到人物，定格提问", cta))
        scenes = []
        start = 0
        for visual, line in shots:
            end = start + max(3, (len(line) + 3) // 4)
            scenes.append({"time": f"{start}–{end} 秒", "visual": visual, "voiceover": line})
            start = end
        return {"title": topic, "duration_seconds": start, "scenes": scenes}
    posts = [f"写给{audience}的一次{topic}复盘。{lead}。"]
    posts.extend(f"{point}。" for point in notes[1:])
    posts.extend(["下次复盘时，把行动、成本和结果记在同一行，逐项核对。", cta])
    return {"posts": [f"{i}/{len(posts)}　{p}" for i, p in enumerate(posts, 1)]}


def _intel(prompt: str, data: dict) -> dict:
    industry = data.get("industry") or _label(prompt, "行业|赛道") or "竞品"
    audience = data.get("audience", "产品团队")
    feed = data.get("feed", data)
    items = feed.get("items")
    if items is None:
        titles = re.findall(r"(?:竞品标题|标题)\s*[:：]\s*([^\n。；]+)", prompt)
        items = [{"title": title} for title in titles]
    items = [{"title": item} if isinstance(item, str) else item for item in items]
    diff = feed.get("diff", {})
    changed = {i["id"]: i["before"] for i in diff.get("changed", [])}
    added = {item.get("id") or item["title"] for item in diff.get("added", items)}
    opportunities = []
    for item in items:
        title = item["title"]
        evidence = item.get("summary") or title
        if re.search("价格|降价|免费|元|套餐|付费", title + evidence):
            action = "按同一订单量重算月费，对照过去三个月的账单，列出切换成本和回收期。"
            risk = "先核对促销截止日期、席位和用量上限，避免把首月优惠当作常态。"
        elif re.search("集成|接口|对接|同步|API", title + evidence):
            action = "用一份脱敏订单走通对接流程，对比人工录入次数和异常恢复时间。"
            risk = "核对接口授权范围和调用限额，再承诺上线日期。"
        else:
            action = f"围绕「{title}」做一页演示，邀请五位目标用户试用，记录完成率。"
            risk = "公告只能证明功能发布，实际使用频次仍需访谈确认。"
        key = item.get("id") or title
        status = "新增" if key in added else "持续跟踪"
        if key in changed:
            status = "变更"
            old = changed[key]
            evidence = (
                f"上期为「{old['title']}，{old['summary']}」。本期为「{title}，{evidence}」。"
            )
        opportunities.append(
            {
                "title": title,
                "status": status,
                "evidence": evidence,
                "action": action,
                "risk": risk,
                "source": item.get("source", ""),
                "url": item.get("url", ""),
            }
        )
    opportunities.sort(key=lambda item: {"变更": 0, "新增": 1, "持续跟踪": 2}[item["status"]])
    removed = [entry["title"] for entry in diff.get("removed", [])]
    changes = (
        f"新增 {len(added)} 条，变更 {len(changed)} 条，移除 {len(removed)} 条，"
        f"未变 {diff.get('unchanged_count', 0)} 条。"
    )
    focus = (
        f"优先核实「{opportunities[0]['title']}」的适用范围。"
        if opportunities
        else "本期没有可验证的在列信号。"
    )
    return {
        "title": f"{industry}竞品周报",
        "summary": f"供{audience}决策。{focus}",
        "changes": changes,
        "removed": removed,
        "opportunities": opportunities,
    }


def _qualify(prompt: str, data: dict) -> dict:
    brief = data.get("brief") or data.get("requirements") or prompt
    text = f"{brief}\n{prompt}"
    money = re.search(r"(?:预算|上限)\s*[:：约为￥¥ ]*([\d,.]+)\s*(万|[kK])?", text)
    weeks = re.search(r"(\d+)\s*(?:个)?(周|星期|天|个月)", text)
    budget = data.get("budget_cny")
    if not budget and money:
        budget = float(money[1].replace(",", "")) * {None: 1, "万": 10000}.get(money[2], 1000)
    timeline = data.get("timeline_weeks")
    if not timeline and weeks:
        timeline = int(weeks[1]) * {"天": 1 / 7, "个月": 4}.get(weeks[2], 1)
    timeline = round(float(timeline or 0), 2)
    scope = [s for s in _paragraphs(brief) if not re.match("^(预算|周期|客户|工期)", s)]
    return {
        "client_name": data.get("client_name") or _label(text, "客户") or "委托方",
        "project_name": data.get("project_name") or _label(text, "项目") or brief[:28],
        "scope": scope or [brief],
        "budget_cny": int(budget or 0),
        "timeline_weeks": int(timeline) if timeline.is_integer() else timeline,
        "daily_rate_cny": int(data.get("daily_rate_cny", 2400)),
        "assumptions": [
            "客户在启动前提供脱敏样本及测试权限。",
            "客户指定一位验收人，在两个工作日内确认反馈。",
        ],
        "exclusions": ["历史数据清洗与迁移", "第三方平台订阅费及上线后的驻场服务"],
    }


def _estimate(lead: dict) -> dict:
    scope = lead["scope"]
    rate = int(lead["daily_rate_cny"])
    phases = [("需求与原型", 2, "双方签字确认流程原型、样本与验收用例。")]
    phases.extend(
        (f"开发与联调 {i}", 3, f"{item}。用约定样本演示正常及异常流程。")
        for i, item in enumerate(scope, 1)
    )
    phases.append(("验收与交接", 2, "通过回归用例，移交源码、部署说明及操作手册。"))
    wbs = [
        {"phase": phase, "days": days, "amount_cny": days * rate, "acceptance": check}
        for phase, days, check in phases
    ]
    days = sum(row["days"] for row in wbs)
    price = days * rate
    issues = []
    if not 0 < price <= lead["budget_cny"]:
        issues.append("请确认预算上限或缩小首期交付范围")
    if days > lead["timeline_weeks"] * 5:
        issues.append("按每周五个工作日计算无法按期交付，请协商分期上线")
    return {
        **lead,
        "title": f"{lead['project_name']}项目工作说明书",
        "wbs": wbs,
        "total_days": days,
        "quote_cny": price,
        "score": 1 if not issues else 0,
        "issues": issues,
        "payment_terms": "签约预付 40%，联调通过支付 40%，验收交接后支付 20%。",
        "change_policy": "新增范围须经双方书面确认费用和工期后排期。验收后提供 30 天缺陷修复。",
    }


def compose(kind: str, prompt: str, context_data: Any) -> dict:
    if isinstance(context_data, dict):
        data = context_data
    elif isinstance(context_data, list):
        data = {"items": context_data}
    else:
        data = {"source_text": context_data}
    if kind in {
        "extract_insights",
        "draft_wechat",
        "draft_xhs",
        "draft_short_video",
        "draft_thread",
    }:
        return _content(kind, prompt, data)
    if kind == "analyze_opportunities":
        return _intel(prompt, data)
    if kind == "qualify_lead":
        return _qualify(prompt, data)
    if kind == "estimate_wbs":
        return _estimate(data if "scope" in data else _qualify(prompt, data))
    topic = data.get("topic") or _label(prompt, "主题|标题") or prompt[:60]
    notes = _paragraphs(data.get("source_text") or data.get("brief") or prompt)
    return {
        "task_kind": kind,
        "title": topic,
        "summary": f"围绕「{topic}」整理了 {len(notes)} 项要点。",
        "key_points": notes,
        "next_action": f"请负责人核对「{topic}」的依据、交付时间与验收标准。",
    }
