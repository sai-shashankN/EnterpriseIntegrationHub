from __future__ import annotations

import json
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATEWAY = ROOT / "gateway"
sys.path.insert(0, str(GATEWAY))

from app.config import Settings  # noqa: E402
from app.agentops.workflow import ITSupportWorkflow  # noqa: E402


def run() -> dict:
    cases = json.loads((ROOT / "evaluations" / "it_support_cases.json").read_text(encoding="utf-8"))
    workflow = ITSupportWorkflow(
        Settings(
            DATABASE_URL="sqlite+aiosqlite:///unused.db",
            API_KEY="eval",
            AGENTOPS_BACKEND="deterministic",
        )
    )
    results = []
    for case in cases:
        started = time.perf_counter()
        state = workflow.invoke(
            employee_id="E-EVAL",
            query=case["query"],
            affected_system=case["system"],
            severity=case["severity"],
        )
        latency_ms = round((time.perf_counter() - started) * 1000, 3)
        checks = {
            "category": state["category"] == case["category"],
            "action": state["proposed_action"] == case["action"],
            "approval": state["approval_required"] == case["approval"],
            "status": state["status"] == case["status"],
            "policy_grounding": bool(state.get("policy_hits")) or case["category"] == "general",
            "trace_complete": len(state.get("spans", [])) >= 6,
        }
        results.append(
            {
                "id": case["id"],
                "passed": all(checks.values()),
                "checks": checks,
                "latency_ms": latency_ms,
                "estimated_cost_usd": state.get("estimated_cost_usd", 0),
                "observed": {
                    "category": state["category"],
                    "action": state["proposed_action"],
                    "approval": state["approval_required"],
                    "status": state["status"],
                    "policy_ids": [hit["policy_id"] for hit in state.get("policy_hits", [])],
                },
            }
        )
    latencies = [result["latency_ms"] for result in results]
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "suite": "enterprise-agentops-it-support-v1",
        "backend": "deterministic",
        "case_count": len(results),
        "passed": sum(result["passed"] for result in results),
        "pass_rate": round(sum(result["passed"] for result in results) / len(results), 4),
        "latency_ms": {
            "mean": round(statistics.mean(latencies), 3),
            "p50": round(statistics.median(latencies), 3),
            "p95": round(sorted(latencies)[max(round(len(latencies) * 0.95) - 1, 0)], 3),
            "max": round(max(latencies), 3),
        },
        "estimated_total_cost_usd": round(sum(result["estimated_cost_usd"] for result in results), 8),
        "results": results,
    }
    output = ROOT / "artifacts" / "agentops_eval_report.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    report = run()
    print(
        f"{report['passed']}/{report['case_count']} passed | "
        f"p95={report['latency_ms']['p95']}ms | cost=${report['estimated_total_cost_usd']:.8f}"
    )
    raise SystemExit(0 if report["pass_rate"] == 1 else 1)
