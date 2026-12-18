"""Phase 6 agent API. Answers come from typed tools over verified records;
mode is labelled grounded_fallback unless a configured LLM rephrased it."""
import time
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.ai.graph import run_agent
from app.ai.tools import ToolContext
from app.api.v1.deps import CurrentUser, DbSession, require_permission
from app.core.exceptions import AppError
from app.models import (AgentConversation, AgentMessage, AgentRun, Business)
from app.models.base import utcnow
from app.schemas.agent import ChatRequest
from app.services.audit import audit

router = APIRouter(prefix="/agent", tags=["agent"])


def _conversation_or_404(db, m, user, conversation_id):
    conv = db.scalar(select(AgentConversation).where(
        AgentConversation.id == conversation_id,
        AgentConversation.business_id == m.business_id,
        AgentConversation.user_id == user.id))
    if conv is None:
        raise AppError("NOT_FOUND", "Conversation not found", 404)
    return conv


def _conv_summary(conv: AgentConversation) -> dict:
    return {"id": str(conv.id), "title": conv.title,
            "language": conv.language, "status": conv.status,
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
            "updated_at": conv.updated_at.isoformat() if conv.updated_at else None}


def _msg(msg: AgentMessage) -> dict:
    meta = msg.metadata_json or {}
    return {"id": str(msg.id), "role": msg.role, "content": msg.content,
            "sources": msg.sources or [],
            "mode": meta.get("mode"), "tools_called": meta.get("tools_called", []),
            "proposed_actions": meta.get("proposed_actions", []),
            "intent": meta.get("intent"),
            "created_at": msg.created_at.isoformat() if msg.created_at else None}


@router.post("/chat")
def chat(body: ChatRequest, db: DbSession, user: CurrentUser,
         m=Depends(require_permission("report:read"))):
    business = db.get(Business, m.business_id)
    if body.conversation_id:
        conv = _conversation_or_404(db, m, user, body.conversation_id)
    else:
        conv = AgentConversation(
            business_id=m.business_id, user_id=user.id,
            title=body.message.strip()[:80] or "New conversation",
            language="en", status="active", context_json={})
        db.add(conv)
        db.flush()
    db.add(AgentMessage(conversation_id=conv.id, role="user",
                        content=body.message, sources=[], metadata_json={}))
    started = utcnow()
    t0 = time.monotonic()
    ctx = ToolContext(db=db, membership=m, user=user, business=business)
    try:
        result = run_agent(ctx, body.message, body.language,
                           dict(conv.context_json or {}))
        status, error = "completed", None
    except Exception as exc:  # never fabricate an answer on failure
        result = {"intent": "error", "language": "en", "mode": "grounded_fallback",
                  "answer": "I couldn't retrieve that information right now. "
                            "Please try again.",
                  "sources": [], "proposed_actions": [], "tools_called": [],
                  "entities": {}}
        status, error = "failed", f"{type(exc).__name__}: {exc}"
    duration_ms = int((time.monotonic() - t0) * 1000)
    run = AgentRun(business_id=m.business_id, user_id=user.id,
                   conversation_id=conv.id, status=status,
                   intent=result["intent"], tools_called=result["tools_called"],
                   mode=result["mode"], error=error, started_at=started,
                   finished_at=utcnow(), duration_ms=duration_ms)
    db.add(run)
    db.flush()
    db.add(AgentMessage(
        conversation_id=conv.id, role="assistant", content=result["answer"],
        sources=result["sources"],
        metadata_json={"mode": result["mode"], "intent": result["intent"],
                       "tools_called": result["tools_called"],
                       "proposed_actions": result["proposed_actions"],
                       "run_id": str(run.id)}))
    conv.language = result["language"]
    entities = result.get("entities") or {}
    ctx_json = dict(conv.context_json or {})
    if entities.get("customer_id"):
        ctx_json["last_customer_id"] = entities["customer_id"]
        ctx_json["last_customer_name"] = entities.get("customer_name")
    if entities.get("invoice_id"):
        ctx_json["last_invoice_id"] = entities["invoice_id"]
    conv.context_json = ctx_json
    audit(db, action="agent.chat", entity_type="agent_run", entity_id=run.id,
          actor_user_id=user.id, business_id=m.business_id,
          summary={"intent": result["intent"], "mode": result["mode"],
                   "tools_called": result["tools_called"], "status": status})
    db.commit()
    return {"run_id": str(run.id), "conversation_id": str(conv.id),
            "status": status, "answer": result["answer"],
            "language": result["language"], "mode": result["mode"],
            "intent": result["intent"], "sources": result["sources"],
            "proposed_actions": result["proposed_actions"],
            "tools_called": result["tools_called"]}


@router.get("/conversations")
def list_conversations(db: DbSession, user: CurrentUser,
                       m=Depends(require_permission("report:read"))):
    rows = db.scalars(select(AgentConversation).where(
        AgentConversation.business_id == m.business_id,
        AgentConversation.user_id == user.id)
        .order_by(AgentConversation.updated_at.desc())).all()
    return {"items": [_conv_summary(c) for c in rows], "total": len(rows)}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: uuid.UUID, db: DbSession,
                     user: CurrentUser,
                     m=Depends(require_permission("report:read"))):
    conv = _conversation_or_404(db, m, user, conversation_id)
    return {**_conv_summary(conv),
            "messages": [_msg(msg) for msg in conv.messages]}


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, db: DbSession, user: CurrentUser,
            m=Depends(require_permission("report:read"))):
    run = db.scalar(select(AgentRun).where(
        AgentRun.id == run_id, AgentRun.business_id == m.business_id,
        AgentRun.user_id == user.id))
    if run is None:
        raise AppError("NOT_FOUND", "Run not found", 404)
    return {"id": str(run.id), "conversation_id": str(run.conversation_id),
            "status": run.status, "intent": run.intent,
            "tools_called": run.tools_called, "mode": run.mode,
            "error": run.error, "duration_ms": run.duration_ms,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None}
