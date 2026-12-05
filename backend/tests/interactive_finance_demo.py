"""
Interactive demo for Salma (Financial Analyst).

Runs the real agent against the LLM configured in your local .env (GROQ_API_KEY).
Not collected by pytest. Usage (from the repo root or from backend/):

    python backend/tests/interactive_finance_demo.py

Try, for example:
    We have 600k EGP in the bank, spend 95k a month, revenue is 40k growing 8% monthly with a 70% margin. How much should we raise?
    عندنا 200 ألف جنيه والمصاريف 50 ألف في الشهر ومفيش إيرادات، الرن واي كام؟
    ARPU 300 EGP, churn 4% monthly, margin 80%, CAC 1500. Are our unit economics healthy?
"""

import asyncio
import sys
from pathlib import Path

# Make `app` importable however the script is launched (backend/ is two levels up from this file).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_core.messages import AIMessage, HumanMessage

from app.ai.agents.finance import FinanceAgentConfig, run_finance_agent


async def main() -> None:
    config = FinanceAgentConfig(enable_rag=False)  # no ChromaDB needed for the demo
    history = []
    print("Salma (Financial Analyst). Type 'exit' to quit.\n")
    while True:
        message = input("You: ").strip()
        if not message or message.lower() in {"exit", "quit"}:
            break
        res = await run_finance_agent(
            user_message=message,
            workspace_id="demo_workspace",
            conversation_history=history,
            config=config,
        )
        print(f"\nSalma [{res.status}{' / ' + res.task if res.task else ''}]:\n{res.reply}\n")
        if res.metrics:
            print("Metrics:", {k: v for k, v in res.metrics.items() if v is not None}, "\n")
        if res.deliverable:
            print("----- Deliverable report -----")
            print(res.deliverable.content)
            print("------------------------------\n")
        history += [HumanMessage(content=message), AIMessage(content=res.reply)]


if __name__ == "__main__":
    asyncio.run(main())
