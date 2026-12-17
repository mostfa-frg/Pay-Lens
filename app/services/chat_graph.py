"""Only route labels enter LangGraph. Never trace raw input, claims or amounts."""

from typing import TypedDict
import re
import httpx
from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from opentelemetry import metrics
from app.services.assistant import unavailable
from app.services.chat_reports import report
from app.services.knowledge import help_reply
from app.services.intents import classify

outcomes = metrics.get_meter("paylens.chat").create_counter("chat.decisions")


class State(TypedDict):
    step: str


def run_chat(data, ident, request, cfg, transport):
    plan = classify(data.question)
    result = unavailable(bool(re.search("[ء-ي]", data.question)))

    def guard(state):
        if plan.tool in ("deny", "help"):
            return {"step": plan.tool}
        return {"step": "read" if plan.tool in ident.permissions else "deny"}

    def lookup(state):
        nonlocal result
        result = help_reply(data.question) or result
        return {"step": "done"}

    def read(state):
        nonlocal result
        try:
            result = report(request, data, cfg, ident, plan.tool, transport)
        except HTTPException as e:
            if e.status_code != 409:
                raise
        except (ValueError, KeyError, TypeError, httpx.HTTPError, OSError):
            raise HTTPException(503, "Report unavailable") from None
        return {"step": "done"}

    graph = StateGraph(State)
    graph.add_node("guard", guard)
    graph.add_node("help", lookup)
    graph.add_node("read", read)
    graph.add_edge(START, "guard")
    graph.add_conditional_edges(
        "guard",
        lambda state: state["step"],
        {"deny": END, "help": "help", "read": "read"},
    )
    graph.add_edge("read", END)
    graph.add_edge("help", END)
    graph.compile().invoke({"step": "start"})
    outcomes.add(1, {"tool": plan.tool, "status": result.status})
    return result
