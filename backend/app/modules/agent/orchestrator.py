"""F7 重規劃：收到事件 → 讀 A/B、取 C 匯率、算 B 成本與現金流、取 D 報價 → 重建換匯計畫 → 通知。

Service contract：replan(user_id, event)。
- 去重：同一使用者同一 event_id 只算一次；已完成的再呼叫直接回傳上次結果。失敗的可以重試。
- 過期：expected_revision 必須等於 A 目前的款項版本，否則 409 STALE_REVISION。
- 金額全由 deterministic 工具計算；LLM（若開啟）只選工具與寫說明。不會建立或確認任何交易。
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.agent.models import AgentRun, Notification
from app.modules.agent.reasoner import (
    DeterministicReasoner, Reasoner, configured_reasoner, numbers_grounded, planned_tools,
)
from app.modules.agent.tools import TOOLS, ToolState, money_text
from app.modules.funding.money import dec, fmt
from app.modules.fx import service as fx_service
from app.modules.fx.strategy import DEFAULT_RISK_PROFILE, RISK_PROFILES, triggered_steps

EVENT_TYPES = ("document_confirmed", "fx_changed", "funding_changed", "manual_refresh",
               "obligation_edited", "selection_changed")
# 系統自動送來的事件（A 確認文件／修改款項、B 帳戶或選方案變更）：數字沒變就不發主通知，
# 避免短時間連續變更洗版（DECISIONS：A→C、B 串接 C 的回覆）。使用者自己按的仍一律回報。
AUTOMATIC_EVENTS = ("document_confirmed", "funding_changed", "obligation_edited", "selection_changed")
EVENT_TITLES = {
    "document_confirmed": "新文件已確認，計畫已更新",
    "fx_changed": "匯率變動，計畫已更新",
    "funding_changed": "帳戶或資金變動，計畫已更新",
    "obligation_edited": "款項已修改，計畫已更新",
    "selection_changed": "付款方案已變更，計畫已更新",
    "manual_refresh": "已重新規劃",
    "funding_gap": "台幣可能不足",
    "rate_trigger": "匯率低於參考價",
}


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


# ------------------------------------------------------------------ 差異（純函式）

def diff_summaries(old: dict | None, new: dict) -> list[dict]:
    """比較兩次計畫的輸入摘要，回傳 [{field, label, old, new}]。old 為 None 表示第一次規劃。"""
    changes: list[dict] = []
    old = old or {}
    old_obl = old.get("obligations", {})
    for oid, item in new["obligations"].items():
        before = old_obl.get(oid)
        if before is None:
            if old:
                changes.append({"field": "net_amount", "label": f"新增款項 {item['name']}", "old": None,
                                "new": money_text(item["net_amount"], item["currency"])})
        elif dec(before["net_amount"]) != dec(item["net_amount"]):
            changes.append({"field": "net_amount", "label": f"{item['name']}淨額",
                            "old": money_text(before["net_amount"], before["currency"]),
                            "new": money_text(item["net_amount"], item["currency"])})
    for oid, before in old_obl.items():
        if oid not in new["obligations"]:
            changes.append({"field": "net_amount", "label": f"{before['name']}（已完成或移除）",
                            "old": money_text(before["net_amount"], before["currency"]), "new": None})
    currencies = sorted(set(old.get("required", {})) | set(new["required"]))
    for currency in currencies:
        before, after = old.get("required", {}).get(currency), new["required"].get(currency)
        if before is None and after is None:
            continue
        if before is None or after is None or dec(before) != dec(after):
            changes.append({"field": "fx_plan", "label": "待換外幣",
                            "old": money_text(before, currency) if before is not None else None,
                            "new": money_text(after or "0", currency)})
    for currency, ask in new["asks"].items():
        before = old.get("asks", {}).get(currency)
        if before is not None and dec(before) != dec(ask):
            changes.append({"field": "rate", "label": f"{currency}/TWD 賣出價", "old": before, "new": ask})
    old_banks, new_banks = old.get("exchange_banks", {}), new.get("exchange_banks", {})
    for oid in sorted(set(old_banks) | set(new_banks)):
        before, after = old_banks.get(oid), new_banks.get(oid)
        if old and before != after and oid in new["obligations"]:
            changes.append({"field": "fx_plan", "label": f"{new['obligations'][oid]['name']}換匯銀行",
                            "old": before, "new": after or "未指定"})
    if old and old.get("risk_profile") != new.get("risk_profile"):
        changes.append({"field": "fx_plan", "label": "風險偏好",
                        "old": RISK_PROFILES[old["risk_profile"]].label if old.get("risk_profile") in RISK_PROFILES else None,
                        "new": RISK_PROFILES[new["risk_profile"]].label})
    old_gaps = {g["month"]: g["shortfall_twd"] for g in old.get("funding_gaps", [])}
    new_gaps = {g["month"]: g["shortfall_twd"] for g in new.get("funding_gaps", [])}
    if old_gaps != new_gaps and (old or new_gaps):
        changes.append({"field": "funding_gap", "label": "台幣缺口",
                        "old": _gap_text(old_gaps) if old else None, "new": _gap_text(new_gaps)})
    return changes


def _gap_text(gaps: dict) -> str:
    if not gaps:
        return "無"
    month, amount = max(gaps.items(), key=lambda kv: dec(kv[1]))
    return f"最多 {money_text(amount, 'TWD')}（{month}）"


def _twd_estimate(summary: dict) -> dict[str, Decimal]:
    return {c: dec(req) * dec(summary["asks"][c]) for c, req in summary.get("required", {}).items()
            if c in summary.get("asks", {})}


def changed_fields(changes: list[dict]) -> list[str]:
    seen: list[str] = []
    for change in changes:
        if change["field"] not in seen:
            seen.append(change["field"])
    return seen


def next_action(plans: list[dict], funding: dict) -> str:
    codes = {w["code"] for p in plans for w in p["warnings"]}
    if "DEADLINE_AT_RISK" in codes:
        return "有款項已超過最晚安全換匯日，請立即處理並確認收款方期限。"
    if funding.get("feasible") is False:
        return "台幣可能不足：請到「資金與現金流」補資金或調整付款方式，再重新規劃。"
    steps = sorted((s | {"currency": p["currency"]} for p in plans for s in p["steps"]),
                   key=lambda s: s["date"])
    if not steps:
        return "目前沒有需要換匯的金額，既有外幣已足夠。"
    first = steps[0]
    return (f"下一步：{first['date']} 前換 {money_text(first['amount'], first['currency'])}"
            f"（{first['reason']}），可在「智慧換匯」查看完整時程。系統不會自動下單。")


def summarize(changes: list[dict], side: str, first_run: bool) -> str:
    if side == "old" and first_run:
        return "尚無先前的換匯計畫"
    parts = [f"{c['label']} {c[side]}" for c in changes if c[side] is not None]
    return "；".join(parts)[:500] or ("無變化" if side == "new" else "—")


# ------------------------------------------------------------------ 主要流程

def _validate_event(session: Session, user_id: UUID, event: dict) -> dict:
    """確認事件屬於這位使用者。回傳事件相關的補充資訊。"""
    kind = event["type"]
    if kind == "document_confirmed":
        from app.modules.documents.service import get_pending_document_events
        pending = {e["event_id"]: e for e in get_pending_document_events(user_id, session)}
        if event["event_id"] not in pending:
            raise _error(404, "EVENT_NOT_FOUND", "找不到這個待處理的文件事件。")
        return {"document_event": pending[event["event_id"]]}
    if kind == "fx_changed":
        try:
            row = fx_service.find_fx_event(session, user_id, UUID(event["event_id"]))
        except ValueError:
            row = None
        if row is None:
            raise _error(404, "EVENT_NOT_FOUND", "找不到這個匯率事件。")
        return {"previous_rate": fx_service.previous_rate(session, user_id, row),
                "rate": {"currency": row.currency, "ask": fmt(row.ask)}}
    return {}


def _cached(run: AgentRun) -> dict:
    return {**run.result, "deduplicated": True}


def _start_run(session: Session, user_id: UUID, event: dict, revision: int, reasoner: str) -> AgentRun:
    run = session.scalars(select(AgentRun).where(AgentRun.user_id == user_id,
                                                 AgentRun.event_id == event["event_id"])).first()
    if run is None:
        run = AgentRun(id=uuid4(), user_id=user_id, event_id=event["event_id"], event_type=event["type"],
                       revision=revision, status="running", tool_names=[], attempts=1, reasoner=reasoner,
                       result={})
        session.add(run)
    else:
        run.status, run.error_code, run.revision = "running", None, revision
        run.attempts += 1
        run.reasoner = reasoner
    try:
        session.commit()
    except IntegrityError as error:  # 同一事件同時被送兩次
        session.rollback()
        raise _error(409, "RUN_IN_PROGRESS", "這個事件正在重新規劃，請稍後再查看。") from error
    return run


def _notification(user_id: UUID, event: dict, kind: str, revision: int, *, old: str, new: str,
                  action: str, changes: list[dict], explanation: str | None = None,
                  severity: str = "info") -> Notification:
    return Notification(id=uuid4(), user_id=user_id, event_id=event["event_id"], type=kind,
                        title=EVENT_TITLES.get(kind, "通知"), old_summary=old, new_summary=new,
                        action=action, explanation=explanation, changes=changes, severity=severity,
                        revision=revision, created_at=datetime.now(timezone.utc))


def serialize_notification(row: Notification) -> dict:
    return {"id": str(row.id), "event_id": row.event_id, "type": row.type, "title": row.title,
            "old_summary": row.old_summary, "new_summary": row.new_summary, "action": row.action,
            "explanation": row.explanation, "changes": row.changes, "severity": row.severity,
            "read_at": row.read_at.isoformat() if row.read_at else None, "revision": row.revision,
            "created_at": row.created_at.isoformat() if row.created_at else None, "is_mock": True}


def _template_explanation(event: dict, changes: list[dict], extra: dict) -> str:
    if event["type"] == "fx_changed" and extra.get("previous_rate"):
        # 舊值以這次比較表的「賣出價」那一列為準（上一份計畫實際用的報價）；沒有才用事件前的報價
        row = next((c for c in changes if "賣出價" in str(c.get("label", "")) and c.get("old")), None)
        before = row["old"] if row else extra["previous_rate"]["ask"]
        text = (f"示範匯率事件：{extra['rate']['currency']} 賣出價由 {before} "
                f"變為 {extra['rate']['ask']}，已用新報價重算換匯時程與台幣估算。")
    elif event["type"] == "document_confirmed":
        text = "已依新確認的文件重算款項淨額、待換外幣與換匯時程。"
    elif event["type"] == "funding_changed":
        text = "你的帳戶或連結有變動，已依新的可用外幣與台幣重算待換外幣、換匯時程與台幣是否足夠。"
    elif event["type"] == "obligation_edited":
        text = "你修改了款項內容（金額、截止日或付款方式），已依新資料重算待換外幣與換匯時程。"
    elif event["type"] == "selection_changed":
        text = "你在付款比較改選了方案，已改用該方案的換匯銀行與最晚匯出日重排換匯時程。"
    else:
        text = "已依目前的款項、資金與匯率重新規劃。"
    if not changes:
        text += "這次沒有數字變動。"
    return text + "匯率預測區間僅供參考、不保證；所有資料皆為模擬。"


def replan(session: Session, user_id: UUID, event: dict, *, reasoner: Reasoner | None = None) -> dict:
    """event: {event_id, type, expected_revision, risk_profile?}"""
    from app.modules.payments.service import current_user_revision

    if event["type"] not in EVENT_TYPES:
        raise _error(422, "UNSUPPORTED_EVENT", "不支援的事件類型。")
    # 沒指定時沿用使用者上一次的風險偏好（A、B 自動觸發不會帶這個欄位），第一次才用預設
    risk_profile = event.get("risk_profile") or \
        (fx_service.latest_summary(session, user_id) or {}).get("risk_profile") or DEFAULT_RISK_PROFILE
    if risk_profile not in RISK_PROFILES:
        raise _error(422, "UNSUPPORTED_RISK_PROFILE", "不支援的風險偏好。")

    existing = session.scalars(select(AgentRun).where(AgentRun.user_id == user_id,
                                                      AgentRun.event_id == event["event_id"])).first()
    if existing is not None and existing.status == "completed":
        return _cached(existing)
    if existing is not None and existing.status == "running":
        raise _error(409, "RUN_IN_PROGRESS", "這個事件正在重新規劃，請稍後再查看。")

    revision = current_user_revision(session, user_id)
    if event["expected_revision"] != revision:
        raise _error(409, "STALE_REVISION", "款項資料已更新，請重新整理後再重新規劃。")
    extra = _validate_event(session, user_id, event)

    reasoner = reasoner or configured_reasoner()
    run = _start_run(session, user_id, event, revision, reasoner.name)
    run_id = run.id
    try:
        result = _execute(session, user_id, event, run, reasoner, risk_profile, revision, extra)
    except Exception as error:  # noqa: BLE001 記錄失敗，讓同一事件可重試
        session.rollback()
        failed = session.get(AgentRun, run_id)
        if failed is not None:
            failed.status = "failed"
            failed.error_code = (error.detail.get("code") if isinstance(error, HTTPException)
                                 and isinstance(error.detail, dict) else type(error).__name__)[:64]
            session.commit()
        _mark_document_event(session, user_id, event, succeeded=False)
        if isinstance(error, HTTPException):
            raise
        raise _error(503, "AGENT_RUN_FAILED", "重新規劃失敗，請稍後重試同一事件。") from error
    _mark_document_event(session, user_id, event, succeeded=True)
    return result


def _mark_document_event(session: Session, user_id: UUID, event: dict, *, succeeded: bool) -> None:
    if event["type"] != "document_confirmed":
        return
    from app.modules.documents.service import mark_document_event_processed
    try:
        mark_document_event_processed(user_id, UUID(event["event_id"]), succeeded=succeeded,
                                      session=session)
    except (HTTPException, ValueError):
        session.rollback()


def compute_changes(old: dict | None, new: dict, event_type: str) -> list[dict]:
    """舊／新輸入摘要的差異；匯率事件另加「以目前報價估算的台幣」變化。"""
    changes = diff_summaries(old, new)
    if old and event_type == "fx_changed":
        before, after = _twd_estimate(old), _twd_estimate(new)
        for currency in sorted(set(before) & set(after)):
            if before[currency] != after[currency]:
                changes.append({"field": "fx_plan", "label": f"以目前報價估算換 {currency} 所需台幣",
                                "old": money_text(fmt(before[currency].quantize(Decimal('1'))), "TWD"),
                                "new": money_text(fmt(after[currency].quantize(Decimal('1'))), "TWD")})
    return changes


def _execute(session: Session, user_id: UUID, event: dict, run: AgentRun, reasoner: Reasoner,
             risk_profile: str, revision: int, extra: dict) -> dict:
    state = ToolState(session=session, user_id=user_id, risk_profile=risk_profile, event_type=event["type"])
    outputs: dict[str, object] = {}
    tool_log: list[dict] = []

    def execute(name: str):
        if name not in outputs:  # 同一個工具在一次執行中只跑一次
            outputs[name] = TOOLS[name].run(state)
            tool_log.append({"name": name, "owner": TOOLS[name].owner})
        return outputs[name]

    llm_failed = False
    try:
        loop = reasoner.run({**event, "details": extra}, execute)
        used_reasoner = loop.reasoner + ("（模擬）" if loop.is_mock and "mock" not in loop.reasoner else "")
        llm_failed = loop.failed
    except Exception:  # noqa: BLE001 LLM／Gateway 失敗：退回規則式，不擋重規劃
        loop, llm_failed = None, True
        used_reasoner = f"{reasoner.name}→deterministic"
    for name in planned_tools(event["type"]):  # 不論 LLM 選了什麼，必要工具一定執行
        execute(name)

    computed = state.computed
    old_summary = fx_service.latest_summary(session, user_id)
    changes = compute_changes(old_summary, computed["summary"], event["type"])
    facts = {"event_type": event["type"], "changes": changes, "tool_outputs": outputs,
             "action": next_action(computed["plans"], computed["funding_check"]), **extra}
    explanation = None
    if loop is not None and loop.explanation:
        if numbers_grounded(loop.explanation, facts):
            explanation = ("（模擬 AI 說明）" if loop.is_mock else "") + loop.explanation
        else:
            used_reasoner += "（說明含未經工具驗證的數字，已改用模板）"
    if explanation is None:
        explanation = _template_explanation(event, changes, extra)
        if llm_failed:
            explanation = "AI 說明暫時無法產生。" + explanation

    plan_rows = fx_service.save_plans(session, user_id, run.id, computed)
    first_run = old_summary is None
    notes = []
    if changes or first_run or event["type"] not in AUTOMATIC_EVENTS:
        notes.append(_notification(user_id, event, event["type"], revision,
                                   old=summarize(changes, "old", first_run),
                                   new=summarize(changes, "new", first_run),
                                   action=facts["action"], changes=changes, explanation=explanation))
    old_gap_months = {g["month"] for g in (old_summary or {}).get("funding_gaps", [])}
    new_gaps = computed["funding_check"].get("gaps", [])
    if new_gaps and {g["month"] for g in new_gaps} != old_gap_months:
        worst = max(new_gaps, key=lambda g: dec(g["shortfall_twd"]))
        notes.append(_notification(
            user_id, event, "funding_gap", revision, severity="warning",
            old=_gap_text({g: "0" for g in old_gap_months}) if old_gap_months else "無缺口",
            new=f"{worst['month']} 可能短少 {money_text(worst['shortfall_twd'], 'TWD')}",
            action="到「資金與現金流」補資金、調整付款方式，或與學校確認分期。", changes=[]))
    for hit in triggered_steps(computed["plans"], computed["rates"])[:3]:
        notes.append(_notification(
            user_id, event, "rate_trigger", revision,
            old=f"參考價 {hit['trigger_ask']}", new=f"目前 {hit['currency']} 賣出價 {hit['ask']}",
            action=f"可考慮提前執行 {hit['date']} 的換匯步驟（{money_text(hit['amount'], hit['currency'])}）。"
                   "這只是提示，系統不會自動下單。", changes=[]))
    session.add_all(notes)

    plans_out = [fx_service.serialize_plan(r) for r in plan_rows if r.currency != "TWD"]
    for out, plan in zip(plans_out, [p for p in computed["plans"]]):
        out["risk_label"] = plan["risk_label"]
        out["twd_estimate_low"], out["twd_estimate_high"] = plan["twd_estimate_low"], plan["twd_estimate_high"]
    result = {
        "run_id": str(run.id), "event_id": event["event_id"], "status": "completed",
        "changed_fields": changed_fields(changes), "plans": plans_out,
        "notifications": [serialize_notification(n) for n in notes],
        "funding_check": computed["funding_check"], "quotes": state.quotes or [],
        "tool_calls": tool_log, "reasoner": used_reasoner, "explanation": explanation,
        "revision": revision, "deduplicated": False, "is_mock": True,
    }
    run.status = "completed"
    run.tool_names = [t["name"] for t in tool_log]
    run.reasoner = used_reasoner[:40]
    run.result = result
    session.commit()
    return result


def process_pending_documents(session: Session, user_id: UUID, risk_profile: str | None = None) -> list[dict]:
    """把 A 的待處理／失敗文件事件逐一重規劃（可重試）。只處理目前版本的事件，舊版本標為已處理。"""
    from app.modules.documents.service import get_pending_document_events
    from app.modules.payments.service import current_user_revision

    results = []
    pending = get_pending_document_events(user_id, session)
    current = current_user_revision(session, user_id)
    for item in pending:
        if item["revision"] != current and item is not pending[-1]:
            # 較舊的事件已被後面的事件涵蓋，最後一個事件重算時會反映全部變更
            _mark_document_event(session, user_id, {"type": "document_confirmed",
                                                    "event_id": item["event_id"]}, succeeded=True)
            results.append({"event_id": item["event_id"], "status": "superseded"})
            continue
        try:
            data = replan(session, user_id, {"event_id": item["event_id"], "type": "document_confirmed",
                                             "expected_revision": current, "risk_profile": risk_profile})
            results.append({"event_id": item["event_id"], "status": data["status"], "run_id": data["run_id"]})
        except HTTPException as error:
            results.append({"event_id": item["event_id"], "status": "failed",
                            "error_code": error.detail.get("code") if isinstance(error.detail, dict) else None})
    return results
