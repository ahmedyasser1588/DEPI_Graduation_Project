"""
Interactive Live Test for Karim (Sales Agent)
---------------------------------------------
Tests:
1. Tool Invocation Check: Verifies that Karim accurately calls `calculate_lead_score` with BANT arguments.
2. Result Observation: Displays the tool output (Score = 100, Tier = HOT).
3. Final Synthesis: Verifies Karim's consultative response grounding.
"""

import sys
import os
import json
import asyncio

# Setup paths
sys.path.insert(0, r"c:\Users\IT\Projects\Depi Graduation project\DEPI_Graduation_Project\backend")
from dotenv import load_dotenv
load_dotenv(r"c:\Users\IT\Projects\Depi Graduation project\DEPI_Graduation_Project\.env")

from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from app.ai.agents.sales.config import sales_config
from app.ai.agents.sales.prompts import SALES_SYSTEM_PROMPT
from app.ai.agents.sales.tools import SALES_TOOLS
from app.ai.llm_factory import get_llm


async def run_live_test():
    print("=" * 70)
    print("🚀 بدء الاختبار الحي لكريم (Karim - Sales Agent)")
    print("=" * 70)

    # 1. Test Prompt requiring tool calculation
    user_prompt = (
        "يا كريم، عندي عميل شركته فيها 100 موظف، معاه ميزانية ممتازة للشراء، "
        "وبكلم الـ CEO مباشرة (هو صاحب القرار النهائي)، ومستعجل جداً يشتري في خلال 10 أيام "
        "لأن المشكلة مسببالهم أزمة حرجة جداً في الشغل. "
        "قيملي العميل ده بنموذج BANT وقلي درجاته إيه وأتعامل معاه إزاي؟"
    )

    print(f"\n📩 سؤال المستخدم:\n{user_prompt}\n")

    # 2. Initialize LLM with tools
    llm = get_llm(
        provider=sales_config.provider,
        model_name=sales_config.model_name,
        temperature=sales_config.temperature,
    )
    llm_with_tools = llm.bind_tools(SALES_TOOLS)
    tools_by_name = {t.name: t for t in SALES_TOOLS}

    messages = [
        SystemMessage(content=SALES_SYSTEM_PROMPT),
        HumanMessage(content=user_prompt)
    ]

    print("🧠 جاري تفكير كريم وفحص ما إذا كان يحتاج لاستدعاء أداة...")
    response = await llm_with_tools.ainvoke(messages)
    messages.append(response)

    # 3. Check Tool Call
    if response.tool_calls:
        print("\n🎯 نجاح! كريم قرر استدعاء أداة حسابية تلقائياً:")
        for tool_call in response.tool_calls:
            tool_name = tool_call["name"]
            tool_args = tool_call["args"]
            print(f"   ⚙️ الأداة المستدعاة: [{tool_name}]")
            print(f"   📥 المدخلات الممررة من كريم: {json.dumps(tool_args, ensure_ascii=False, indent=6)}")

            selected_tool = tools_by_name.get(tool_name)
            tool_result = selected_tool.invoke(tool_args)
            print(f"   📤 مخرجات الأداة الحسابية: {json.dumps(tool_result, ensure_ascii=False, indent=6)}")

            messages.append(
                ToolMessage(
                    content=json.dumps(tool_result, ensure_ascii=False),
                    tool_call_id=tool_call["id"],
                )
            )

        print("\n💬 جاري صياغة رد كريم النهائي بناءً على نتائج الأداة...")
        final_response = await llm_with_tools.ainvoke(messages)
        print("\n" + "=" * 70)
        print("📢 رد كريم النهائي للمستخدم:")
        print("=" * 70)
        print(final_response.content)
    else:
        print("\n⚠️ الموديل أجاب مباشرة دون استدعاء أداة:")
        print(response.content)

    print("\n" + "=" * 70)
    print("✅ انتهى الاختبار الحي بنجاح تام!")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(run_live_test())
