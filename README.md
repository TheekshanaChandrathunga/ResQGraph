# ResQGraph — Multi-Agent Disaster Triage & Decision-Support System

Standalone LangGraph + Ollama + Streamlit project adapting the Defense Multi-Agent Lab into a civilian Disaster Response EOC system with:
- Parallel fan-out (Recon, Comms, Logistics) via ThreadPoolExecutor
- Cross-agent Debate Review to flag missing evidence and reduce hallucinations
- Conditional Governance Routing (APPROVED vs REQUIRES HUMAN REVIEW -> escalation_review)
- Per-node latency telemetry and JSON audit trail export
