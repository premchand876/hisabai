"""LangGraph agent graph:
context -> classify_intent -> plan_tools -> call_tools -> compose_answer
-> create_proposal -> END.

The LLM (when configured) only rephrases the grounded answer; tool
selection, permissions and arithmetic are deterministic backend code."""
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy import select

from app.ai import intents as I
from app.ai.compose import compose
from app.ai.llm import llm_configured, rephrase
from app.ai.tools import MAX_TOOLS_PER_RUN, TOOLS, ToolContext
from app.models import Customer, Invoice

INTENT_TOOLS = {
    "overdue": ["get_overdue_invoices"],
    "customer_balance": ["get_customer_balance"],
    "customer_invoices": ["get_customer_invoices"],
    "payment_history": ["get_payment_history"],
    "monthly_revenue": ["calculate_monthly_revenue"],
    "monthly_expenses": ["calculate_monthly_expenses"],
    "cash_flow": ["analyze_cash_flow"],
    "dashboard_summary": ["analyze_cash_flow"],
    "forecast": ["forecast_cash_flow"],
    "reminder_draft": ["generate_payment_reminder"],
    "send_reminder": ["send_payment_reminder"],
    "record_payment": ["record_payment"],
    "report": ["generate_financial_report"],
    "greeting": [],
    "unsupported": [],
}


class AgentState(TypedDict, total=False):
    ctx: ToolContext
    message: str
    language: str
    conversation_context: dict
    intent: str
    entities: dict
    planned_tools: list
    tool_results: list
    tools_called: list
    answer: str
    mode: str
    sources: list
    proposed_actions: list


def _node_context(state: AgentState) -> AgentState:
    ctx = state["ctx"]
    state["language"] = I.detect_language(state["message"],
                                          state.get("language"))
    return state


def _node_classify(state: AgentState) -> AgentState:
    ctx, msg = state["ctx"], state["message"]
    intent = I.classify(msg)
    customers = list(ctx.db.scalars(select(Customer).where(
        Customer.business_id == ctx.business_id)).all())
    cust = I.find_customer(msg, customers)
    conv_ctx = state.get("conversation_context") or {}
    if cust is None and any(p in msg.lower() for p in I.PRONOUNS):
        last_id = conv_ctx.get("last_customer_id")
        cust = next((c for c in customers if str(c.id) == str(last_id)), None)
    # invoice number mentioned verbatim?
    invoice = None
    for inv in ctx.db.scalars(select(Invoice).where(
            Invoice.business_id == ctx.business_id)).all():
        if inv.invoice_number.lower() in msg.lower():
            invoice = inv
            break
    if invoice is not None and cust is None:
        cust = next((c for c in customers if c.id == invoice.customer_id), None)
    year, month = I.extract_month_year(msg, ctx.today)
    amount = I.extract_amount(msg)
    state["intent"] = intent
    state["entities"] = {
        "customer_id": str(cust.id) if cust else None,
        "customer_name": cust.name if cust else None,
        "invoice_id": str(invoice.id) if invoice else None,
        "invoice_number": invoice.invoice_number if invoice else None,
        "year": year, "month": month,
        "amount": str(amount) if amount is not None else None,
        "days": I.extract_days(msg),
    }
    return state


def _node_plan(state: AgentState) -> AgentState:
    state["planned_tools"] = INTENT_TOOLS.get(state["intent"], [])[:MAX_TOOLS_PER_RUN]
    return state


def _tool_kwargs(name: str, state: AgentState) -> dict:
    e = state["entities"]
    if name in ("get_customer_invoices", "get_customer_balance",
                "get_payment_history"):
        return {"customer_id": e["customer_id"]}
    if name in ("calculate_monthly_revenue", "calculate_monthly_expenses"):
        return {"year": e["year"], "month": e["month"]}
    if name == "forecast_cash_flow":
        return {"days": e["days"]}
    if name == "generate_payment_reminder":
        return {"invoice_id": e["invoice_id"], "customer_id": e["customer_id"],
                "language": state["language"]}
    if name == "record_payment":
        return {"customer_id": e["customer_id"], "amount": e["amount"]}
    if name == "send_payment_reminder":
        return {"invoice_id": e["invoice_id"], "customer_id": e["customer_id"]}
    return {}


def _node_call_tools(state: AgentState) -> AgentState:
    ctx = state["ctx"]
    results, called = [], []
    for name in state["planned_tools"][:MAX_TOOLS_PER_RUN]:
        fn = TOOLS[name]
        results.append(fn(ctx, **_tool_kwargs(name, state)))
        called.append(name)
    state["tool_results"] = results
    state["tools_called"] = called
    return state


def _node_compose(state: AgentState) -> AgentState:
    ctx = state["ctx"]
    result = state["tool_results"][0] if state["tool_results"] else None
    grounded = compose(state["intent"], result, state["language"], ctx.currency)
    state["answer"] = grounded
    state["mode"] = "grounded_fallback"
    if llm_configured() and state["intent"] not in ("greeting", "unsupported"):
        rewritten = rephrase(grounded_answer=grounded,
                             language=state["language"])
        if rewritten:
            state["answer"] = rewritten
            state["mode"] = "llm"
    return state


def _node_proposal(state: AgentState) -> AgentState:
    sources, actions, seen = [], [], set()
    for r in state["tool_results"]:
        for src in r.get("sources", []):
            key = (src.get("type"), src.get("id"))
            if key not in seen:
                seen.add(key)
                sources.append(src)
        actions.extend(r.get("proposed_actions", []))
    state["sources"] = sources
    state["proposed_actions"] = actions
    return state


def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("context", _node_context)
    graph.add_node("classify_intent", _node_classify)
    graph.add_node("plan_tools", _node_plan)
    graph.add_node("call_tools", _node_call_tools)
    graph.add_node("compose_answer", _node_compose)
    graph.add_node("create_proposal", _node_proposal)
    graph.set_entry_point("context")
    graph.add_edge("context", "classify_intent")
    graph.add_edge("classify_intent", "plan_tools")
    graph.add_edge("plan_tools", "call_tools")
    graph.add_edge("call_tools", "compose_answer")
    graph.add_edge("compose_answer", "create_proposal")
    graph.add_edge("create_proposal", END)
    return graph.compile()


_GRAPH = None


def run_agent(ctx: ToolContext, message: str, language: str | None = None,
              conversation_context: dict | None = None) -> dict[str, Any]:
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph()
    final = _GRAPH.invoke({
        "ctx": ctx, "message": message, "language": language or "",
        "conversation_context": conversation_context or {},
        "tool_results": [], "tools_called": [], "sources": [],
        "proposed_actions": [],
    })
    return {
        "intent": final["intent"], "language": final["language"],
        "answer": final["answer"], "mode": final["mode"],
        "sources": final["sources"],
        "proposed_actions": final["proposed_actions"],
        "tools_called": final["tools_called"],
        "entities": final["entities"],
        "tool_results": final["tool_results"],
    }
