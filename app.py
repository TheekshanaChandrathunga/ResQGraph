import json
import time
from pathlib import Path

import pandas as pd
import streamlit as st

from graph import build_resqgraph
from telemetry import save_audit_json

st.set_page_config(page_title="ResQGraph — Multi-Agent Disaster EOC", layout="wide")
st.title("ResQGraph — Multi-Agent Disaster Triage & Decision-Support System")
st.caption("Parallel LangGraph pipeline | Cross-agent Debate | Conditional Human-in-the-Loop Governance")

SCENARIO_DIR = Path("scenarios")


def load_scenarios():
    items = {}
    if SCENARIO_DIR.exists():
        for p in sorted(SCENARIO_DIR.glob("*.txt")):
            items[p.stem.replace("_", " ").title()] = p.read_text(encoding="utf-8")
    return items


# ── Sidebar Controls ──────────────────────────────────────────────────────────
with st.sidebar:
    st.header("Model & Runtime Settings")
    model_name = st.text_input("Ollama Model", value="qwen2.5:0.5b", help="e.g., qwen2.5:0.5b, gemma3:4b, gemma3:12b")
    temperature = st.slider("Temperature", 0.0, 1.0, 0.2, 0.05)
    num_predict = st.slider("Max Output Tokens (num_predict)", 150, 800, 300, 50)
    num_ctx = st.selectbox("Context Window (num_ctx)", [1024, 2048, 4096], index=1)
    num_thread = st.number_input("CPU Threads (num_thread)", min_value=1, max_value=32, value=8)
    force_escalation = st.checkbox(
        "Force HITL Escalation (Demo)",
        value=False,
        help="Forces governance to route through the escalation_review node for testing/screenshots.",
    )

# ── Scenario Input ────────────────────────────────────────────────────────────
scenarios = load_scenarios()
col_in1, col_in2 = st.columns([2, 1])

with col_in1:
    scenario_choices = ["Custom Input"] + list(scenarios.keys())
    selected_scenario = st.selectbox("Load Sample Scenario", scenario_choices, index=1 if scenarios else 0)
    default_text = scenarios.get(selected_scenario, "") if selected_scenario != "Custom Input" else ""

with col_in2:
    uploaded = st.file_uploader("Or Upload Incident File (.txt, .csv, .json)", type=["txt", "csv", "json"])
    if uploaded is not None:
        raw = uploaded.read().decode("utf-8", errors="ignore")
        default_text = raw
        selected_scenario = uploaded.name

report = st.text_area("Incident Intelligence Report", value=default_text, height=220)

run_btn = st.button("Run Multi-Agent Triage", type="primary", disabled=not report.strip())

if "last_result" not in st.session_state:
    st.session_state.last_result = None

if run_btn:
    graph = build_resqgraph(
        model_name=model_name,
        temperature=temperature,
        num_predict=num_predict,
        num_ctx=num_ctx,
        num_thread=int(num_thread),
        force_escalation=force_escalation,
    )

    stages = ["parallel_intel", "risk", "planner", "debate", "governance", "escalation_review", "commander"]
    stage_labels = {
        "parallel_intel": "Recon + Comms + Logistics (parallel)",
        "risk": "Risk & Severity Analyst",
        "planner": "Response Planner (3 COAs)",
        "debate": "Cross-Agent Debate Review",
        "governance": "Governance & Compliance Audit",
        "escalation_review": "HITL Escalation Review (Conditional)",
        "commander": "Executive Commander Brief",
    }

    progress = st.progress(0)
    status = st.empty()
    result = {
        "report": report,
        "scenario_name": selected_scenario,
        "model_name": model_name,
        "node_latencies": {},
    }

    t0 = time.perf_counter()
    with st.spinner("Running multi-agent analysis pipeline..."):
        for i, step in enumerate(graph.stream(result)):
            node_name = list(step.keys())[0]
            result.update(step[node_name])
            status.text(f"Completed: {stage_labels.get(node_name, node_name)}")
            progress.progress(min(1.0, (i + 1) / len(stages)))

    result["total_latency"] = round(time.perf_counter() - t0, 2)
    status.empty()
    progress.progress(1.0)
    st.session_state.last_result = result
    st.success(f"Analysis complete in {result['total_latency']}s")

# ── Results Dashboard ─────────────────────────────────────────────────────────
res = st.session_state.last_result
if res:
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Severity Level", res.get("risk_level", "UNKNOWN"))
    m2.metric("Confidence", f"{res.get('risk_confidence', 0)} / 100")
    m3.metric("Governance Verdict", res.get("governance_status", "UNKNOWN"))
    m4.metric("Total Latency", f"{res.get('total_latency', 0.0)}s")

    tab_intel, tab_plan, tab_gov, tab_brief, tab_metrics = st.tabs(
        ["1. Parallel Recon", "2. Risk, COAs & Debate", "3. Governance & Escalation", "4. Commander Brief", "5. Latency Metrics"]
    )

    with tab_intel:
        c1, c2, c3 = st.columns(3)
        with c1:
            st.subheader("Field Recon & Triage")
            st.write(res.get("recon_output", ""))
        with c2:
            st.subheader("Comms & Infrastructure")
            st.write(res.get("comms_output", ""))
        with c3:
            st.subheader("Relief & Logistics")
            st.write(res.get("logistics_output", ""))

    with tab_plan:
        st.subheader("Risk & Severity Assessment")
        st.write(res.get("risk_output", ""))
        st.subheader("Courses of Action (COAs)")
        st.write(res.get("planner_output", ""))
        st.subheader("Cross-Agent Debate Review")
        st.write(res.get("debate_output", ""))

    with tab_gov:
        st.subheader("Governance & Compliance Audit")
        if res.get("needs_escalation"):
            st.warning("Conditional Edge Triggered: Routed through Escalation Review.")
        else:
            st.success("Approved path taken: Routed directly to Commander Brief.")
        st.write(res.get("governance_output", ""))
        if res.get("escalation_output"):
            st.subheader("Escalation Review Notes")
            st.write(res.get("escalation_output", ""))

    with tab_brief:
        st.subheader("Executive Commander Brief")
        st.info(res.get("commander_brief", ""))
        st.divider()
        st.subheader("Human-in-the-Loop Final Decision")
        decision = st.radio("Commander Decision", ["Approve", "Reject", "Hold for Revision"], horizontal=True)
        notes = st.text_input("Commander Notes (saved to audit trail)", placeholder="Add rationale or conditions...")
        if st.button("Save Audit Record (JSON)"):
            out_path = save_audit_json(res, decision, notes)
            st.success(f"Saved audit trail to {out_path}")
            json_bytes = Path(out_path).read_bytes()
            st.download_button(
                label="Download Audit JSON",
                data=json_bytes,
                file_name=Path(out_path).name,
                mime="application/json",
            )

    with tab_metrics:
        latencies = res.get("node_latencies", {})
        if latencies:
            df = pd.DataFrame(
                [{"Stage": k, "Latency (sec)": v} for k, v in latencies.items()]
            )
            st.dataframe(df, use_container_width=True)
            st.bar_chart(df.set_index("Stage"))
