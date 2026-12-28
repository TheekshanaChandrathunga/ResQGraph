import concurrent.futures
import time
from typing import Dict, Any

from langchain_ollama import ChatOllama
from langgraph.graph import StateGraph, END

from schemas import MissionState
from prompts import (
    RECON_PROMPT,
    COMMS_PROMPT,
    LOGISTICS_PROMPT,
    RISK_PROMPT,
    PLANNER_PROMPT,
    DEBATE_PROMPT,
    GOVERNANCE_PROMPT,
    ESCALATION_PROMPT,
    COMMANDER_PROMPT,
)
from telemetry import parse_severity, parse_confidence, parse_governance_status


def create_llm(
    model_name: str = "qwen2.5:0.5b",
    temperature: float = 0.2,
    num_predict: int = 300,
    num_ctx: int = 2048,
    num_thread: int = 8,
) -> ChatOllama:
    return ChatOllama(
        model=model_name,
        temperature=temperature,
        num_predict=num_predict,
        num_ctx=num_ctx,
        num_thread=num_thread,
        repeat_penalty=1.1,
    )


def _safe_invoke(llm: ChatOllama, prompt: str, fallback_label: str) -> str:
    for attempt in range(2):
        try:
            resp = llm.invoke(prompt)
            return resp.content.strip() if hasattr(resp, "content") else str(resp).strip()
        except Exception as exc:
            if attempt == 1:
                return f"[ERROR in {fallback_label}: {exc}]"
            time.sleep(0.5)
    return f"[ERROR in {fallback_label}: unknown failure]"


def build_resqgraph(
    model_name: str = "qwen2.5:0.5b",
    temperature: float = 0.2,
    num_predict: int = 300,
    num_ctx: int = 2048,
    num_thread: int = 8,
    force_escalation: bool = False,
):
    llm = create_llm(model_name, temperature, num_predict, num_ctx, num_thread)

    def _merge_latency(state: MissionState, key: str, elapsed: float) -> Dict[str, float]:
        lat = dict(state.get("node_latencies", {}))
        lat[key] = round(elapsed, 2)
        return lat

    def recon_worker(report: str) -> str:
        return _safe_invoke(llm, RECON_PROMPT.format(report=report), "recon_agent")

    def comms_worker(report: str) -> str:
        return _safe_invoke(llm, COMMS_PROMPT.format(report=report), "comms_agent")

    def logistics_worker(report: str) -> str:
        return _safe_invoke(llm, LOGISTICS_PROMPT.format(report=report), "logistics_agent")

    def parallel_first_layer(state: MissionState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        report = state["report"]
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            fut_recon = ex.submit(recon_worker, report)
            fut_comms = ex.submit(comms_worker, report)
            fut_log = ex.submit(logistics_worker, report)
            recon_res = fut_recon.result()
            comms_res = fut_comms.result()
            log_res = fut_log.result()
        elapsed = time.perf_counter() - t0
        return {
            "recon_output": recon_res,
            "comms_output": comms_res,
            "logistics_output": log_res,
            "node_latencies": _merge_latency(state, "parallel_intel", elapsed),
        }

    def risk_agent(state: MissionState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        prompt = RISK_PROMPT.format(
            recon_output=state.get("recon_output", ""),
            comms_output=state.get("comms_output", ""),
            logistics_output=state.get("logistics_output", ""),
        )
        out = _safe_invoke(llm, prompt, "risk_agent")
        return {
            "risk_output": out,
            "risk_level": parse_severity(out),
            "risk_confidence": parse_confidence(out),
            "node_latencies": _merge_latency(state, "risk", time.perf_counter() - t0),
        }

    def planner_agent(state: MissionState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        prompt = PLANNER_PROMPT.format(risk_output=state.get("risk_output", ""))
        out = _safe_invoke(llm, prompt, "planner_agent")
        return {
            "planner_output": out,
            "node_latencies": _merge_latency(state, "planner", time.perf_counter() - t0),
        }

    def debate_agent(state: MissionState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        prompt = DEBATE_PROMPT.format(
            recon_output=state.get("recon_output", ""),
            comms_output=state.get("comms_output", ""),
            risk_output=state.get("risk_output", ""),
            planner_output=state.get("planner_output", ""),
        )
        out = _safe_invoke(llm, prompt, "debate_agent")
        return {
            "debate_output": out,
            "node_latencies": _merge_latency(state, "debate", time.perf_counter() - t0),
        }

    def governance_agent(state: MissionState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        prompt = GOVERNANCE_PROMPT.format(
            planner_output=state.get("planner_output", ""),
            debate_output=state.get("debate_output", ""),
        )
        out = _safe_invoke(llm, prompt, "governance_agent")
        status = parse_governance_status(out)
        if force_escalation:
            status = "REQUIRES HUMAN REVIEW"
            out = "STATUS: REQUIRES HUMAN REVIEW\n[Demo Override] Forced escalation enabled to demonstrate conditional HITL routing.\n\n" + out
        return {
            "governance_output": out,
            "governance_status": status,
            "needs_escalation": (status == "REQUIRES HUMAN REVIEW"),
            "node_latencies": _merge_latency(state, "governance", time.perf_counter() - t0),
        }

    def route_after_governance(state: MissionState) -> str:
        if state.get("governance_status") == "REQUIRES HUMAN REVIEW":
            return "escalation_review"
        return "commander"

    def escalation_review_agent(state: MissionState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        prompt = ESCALATION_PROMPT.format(
            governance_output=state.get("governance_output", ""),
            debate_output=state.get("debate_output", ""),
        )
        out = _safe_invoke(llm, prompt, "escalation_review")
        return {
            "escalation_output": out,
            "node_latencies": _merge_latency(state, "escalation_review", time.perf_counter() - t0),
        }

    def commander_agent(state: MissionState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        prompt = COMMANDER_PROMPT.format(
            report=state.get("report", ""),
            recon_output=state.get("recon_output", ""),
            comms_output=state.get("comms_output", ""),
            logistics_output=state.get("logistics_output", ""),
            risk_output=state.get("risk_output", ""),
            planner_output=state.get("planner_output", ""),
            debate_output=state.get("debate_output", ""),
            governance_output=state.get("governance_output", ""),
            escalation_output=state.get("escalation_output", "Not triggered (APPROVED path)."),
        )
        out = _safe_invoke(llm, prompt, "commander_agent")
        return {
            "commander_brief": out,
            "node_latencies": _merge_latency(state, "commander", time.perf_counter() - t0),
        }

    builder = StateGraph(MissionState)
    builder.add_node("parallel_intel", parallel_first_layer)
    builder.add_node("risk", risk_agent)
    builder.add_node("planner", planner_agent)
    builder.add_node("debate", debate_agent)
    builder.add_node("governance", governance_agent)
    builder.add_node("escalation_review", escalation_review_agent)
    builder.add_node("commander", commander_agent)

    builder.set_entry_point("parallel_intel")
    builder.add_edge("parallel_intel", "risk")
    builder.add_edge("risk", "planner")
    builder.add_edge("planner", "debate")
    builder.add_edge("debate", "governance")
    builder.add_conditional_edges(
        "governance",
        route_after_governance,
        {
            "escalation_review": "escalation_review",
            "commander": "commander",
        },
    )
    builder.add_edge("escalation_review", "commander")
    builder.add_edge("commander", END)

    return builder.compile()
