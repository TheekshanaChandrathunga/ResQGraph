import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict


def parse_severity(text: str) -> str:
    upper = (text or "").upper()
    for level in ["RED", "ORANGE", "YELLOW", "GREEN"]:
        if re.search(rf"\b{level}\b", upper):
            return level
    return "UNKNOWN"


def parse_confidence(text: str) -> int:
    match = re.search(r"CONFIDENCE[^0-9]{0,15}(\d{1,3})", text or "", re.IGNORECASE)
    if match:
        val = int(match.group(1))
        return max(0, min(100, val))
    return 70


def parse_governance_status(text: str) -> str:
    upper = (text or "").upper()
    if "REQUIRES HUMAN REVIEW" in upper:
        return "REQUIRES HUMAN REVIEW"
    if "APPROVED" in upper:
        return "APPROVED"
    return "REQUIRES HUMAN REVIEW"


def save_audit_json(state: Dict[str, Any], human_decision: str, notes: str, out_dir: str = "exports") -> str:
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"resqgraph_audit_{ts}.json"
    path = Path(out_dir) / filename
    payload = {
        "timestamp_utc": ts,
        "scenario_name": state.get("scenario_name", "Custom Report"),
        "model_name": state.get("model_name", "unknown"),
        "risk_level": state.get("risk_level", "UNKNOWN"),
        "risk_confidence": state.get("risk_confidence", 0),
        "governance_status": state.get("governance_status", "UNKNOWN"),
        "needs_escalation": state.get("needs_escalation", False),
        "total_latency_sec": round(state.get("total_latency", 0.0), 2),
        "node_latencies_sec": state.get("node_latencies", {}),
        "human_decision": human_decision,
        "commander_notes": notes,
        "outputs": {
            "recon_output": state.get("recon_output", ""),
            "comms_output": state.get("comms_output", ""),
            "logistics_output": state.get("logistics_output", ""),
            "risk_output": state.get("risk_output", ""),
            "planner_output": state.get("planner_output", ""),
            "debate_output": state.get("debate_output", ""),
            "governance_output": state.get("governance_output", ""),
            "escalation_output": state.get("escalation_output", ""),
            "commander_brief": state.get("commander_brief", ""),
        },
        "errors": state.get("errors", []),
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return str(path)


def timed_call(fn, *args, **kwargs):
    t0 = time.perf_counter()
    res = fn(*args, **kwargs)
    return res, round(time.perf_counter() - t0, 2)
