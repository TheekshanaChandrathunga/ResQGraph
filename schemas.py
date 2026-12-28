from typing import TypedDict, Dict, Any, List


class MissionState(TypedDict, total=False):
    # Input
    report: str
    scenario_name: str
    model_name: str

    # Parallel Gatherers (Layer 1)
    recon_output: str
    comms_output: str
    logistics_output: str

    # Sequential Analysts (Layer 2)
    risk_output: str
    risk_level: str
    risk_confidence: int
    planner_output: str
    debate_output: str
    governance_output: str
    governance_status: str  # "APPROVED" | "REQUIRES HUMAN REVIEW"

    # Conditional Escalation (Layer 3 - HITL Protocol)
    escalation_output: str
    needs_escalation: bool

    # Final Synthesis
    commander_brief: str

    # Observability / Telemetry
    node_latencies: Dict[str, float]
    total_latency: float
    errors: List[str]
