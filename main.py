"""
main.py — BeanLoop Agent System entry point

Usage:
    ./run.sh          (interactive chat loop)

Authentication:
    Claude: OAuth via the claude CLI  (`claude auth login`)
    Asana:  ASANA_ACCESS_TOKEN env var
    Firecrawl: FIRECRAWL_API_KEY env var

Environment:
    Copy .env.example → .env and fill in the required values.
    python-dotenv loads .env automatically at startup.
"""

import json

import anyio
from dotenv import load_dotenv

from agents import customer_support, marketing
from agents.master import run as master_run
from tools.logger import append_ledger_record
from tools.schema_validator import validate_master_response, validate_work_order

load_dotenv()   # reads .env if present


# ---------------------------------------------------------------------------
# Orchestration loop
# ---------------------------------------------------------------------------

async def run_pipeline(user_message: str) -> None:
    print(f"\n{'='*60}")
    print("BEANLOOP AGENT SYSTEM")
    print(f"{'='*60}")
    print(f"[Master] Input: {user_message!r}\n")

    # ------------------------------------------------------------------
    # Step 1 — Master: classify intent + produce Work Order
    # ------------------------------------------------------------------
    print("[Master] Classifying intent …")
    try:
        work_order = await master_run(user_message)
    except Exception as exc:
        raise RuntimeError(f"Master agent failed: {exc}") from exc

    target_agent = work_order.get("agent", "unknown")
    work_id = work_order.get("work_id", "")
    print(f"[Master] → Routing to: {target_agent!r}  (work_id: {work_id})")

    # Validate Work Order schema
    wo_errors = validate_work_order(work_order)
    if wo_errors:
        print(f"[Master] Work Order validation warnings: {wo_errors}")
        work_order["needs_human_review"] = True

    # Log Work Order to shared ledger
    append_ledger_record(
        "ledger/shared/work_orders.jsonl",
        {**work_order, "status": "pending", "response_summary": ""},
    )

    # ------------------------------------------------------------------
    # Step 2 — Delegate to appropriate sub-agent
    # ------------------------------------------------------------------
    if target_agent == "customer_support":
        print("\n[CustomerSupportAgent] Running …")
        sub_response = await customer_support.run(work_order)

    elif target_agent == "marketing":
        print("\n[MarketingAgent] Running …")
        sub_response = await marketing.run(work_order)

    else:
        print(f"[Master] Unknown agent target: {target_agent!r}. Escalating.")
        sub_response = {
            "work_id": work_id,
            "status": "needs_review",
            "actions_taken": [f"Unknown agent: {target_agent}"],
            "result": {"summary": "Could not route request."},
            "citations": [],
            "notes": "Master could not determine agent.",
            "followups": ["Clarify the request and retry."],
        }

    # ------------------------------------------------------------------
    # Step 3 — Update Work Order record in shared ledger
    # ------------------------------------------------------------------
    append_ledger_record(
        "ledger/shared/work_orders.jsonl",
        {
            "work_id": work_id,
            "status": sub_response.get("status"),
            "response_summary": sub_response.get("result", {}).get("summary", ""),
        },
    )

    # ------------------------------------------------------------------
    # Step 4 — Compose and validate Master's final response
    # ------------------------------------------------------------------
    master_response = {
        "task_type": work_order.get("task_type"),
        "priority": "high" if sub_response.get("status") == "needs_review" else "medium",
        "needs_human_review": sub_response.get("status") == "needs_review",
        "missing_information": [],
        "actions_taken": sub_response.get("actions_taken", []),
        "summary": sub_response.get("result", {}).get("summary", "No summary available."),
        "next_steps": sub_response.get("followups", []),
        "citations": sub_response.get("citations", []),
    }

    mr_errors = validate_master_response(master_response)
    if mr_errors:
        print(f"[Master] Response schema warnings: {mr_errors}")
        master_response["needs_human_review"] = True

    # Log Master run record
    master_record_id = append_ledger_record(
        "ledger/master/runs.jsonl",
        {
            "agent": "master",
            "task_type": work_order.get("task_type", "unknown"),
            "status": sub_response.get("status", "unknown"),
            "work_orders_issued": [work_id],
            "tools_called": [target_agent],
            "summary": master_response["summary"],
            "needs_human_review": master_response["needs_human_review"],
        },
    )
    master_response["ledger_record_id"] = master_record_id

    # ------------------------------------------------------------------
    # Step 5 — Print structured output
    # ------------------------------------------------------------------
    print(f"\n{'='*60}")
    print("BEANLOOP RESPONSE")
    print(f"{'='*60}")
    print(f"  Summary : {master_response['summary']}")
    if master_response.get("next_steps"):
        print("  Next steps:")
        for step in master_response["next_steps"]:
            print(f"    • {step}")
    if master_response.get("needs_human_review"):
        print("  ⚠  Human review requested.")
    print(f"{'='*60}\n")


# ---------------------------------------------------------------------------
# Interactive chat loop
# ---------------------------------------------------------------------------

async def chat_loop() -> None:
    print(f"\n{'='*60}")
    print("  BEANLOOP AGENT SYSTEM")
    print("  Type your request below. Type 'exit' or 'quit' to stop.")
    print(f"{'='*60}\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\nGoodbye!")
            break

        if not user_input:
            continue

        if user_input.lower() in {"exit", "quit"}:
            print("Goodbye!")
            break

        try:
            await run_pipeline(user_input)
        except Exception as exc:
            print(f"\n[Error] {exc}\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    anyio.run(chat_loop)
