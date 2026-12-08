# تقرير مراجعة شاملة لجميع الـ AI Agents (مقارنةً بـ Karim / Sales)

تمت مراجعة جميع مجلدات الـ Agents (`backend/app/ai/agents/*`)، وطبقة الـ Orchestration (`backend/app/ai/orchestration/*`)، وربط الـ Controller (`backend/app/controllers/chat_controller.py`).

---

## 1. جدول المقارنة السريع

| الموظف | الدور (`Category`) | حالة الكود داخل مجلده | الربط في `ChatController` و `Alex` | الحالة العامة وأهم النواقص |
| :--- | :--- | :--- | :--- | :--- |
| **Karim** (`sales`) | `sales_specialist` | مكتمل ✅ | Sync + Stream + Alex ✅ | المرجع الكامل حالياً |
| **Salma** (`finance`) | `financial_analyst` | مكتمل وقوي ✅ | Sync + Stream + Alex ⚠️ | لا تستعلم من جداول CSV/Excel (`query_structured_workspace_data`) ولا `web_search`، والـ Notion عندها مقتصر على تصدير آخر Deliverable فقط، وAlex لا يمرر لها `conversation_history` أو يعيد `marketplace_upsells` |
| **Youssef** (`pitch`) | `pitch_advisor` | مكتمل من جوه ✅ | **ربطه ناقص في الكونترولر** ⚠️ | الكونترولر لا يستدعي `stream_pitch_agent`، ولا يمرر `conversation_history` أو `callbacks`، ويحفظ أي رسالة دردشة كـ `Deliverable`، ويُضيع كروت الـ Upsell، وتنقصه أداتا `write_to_notion_tool` و`rag_tool` |
| **Nora** (`marketing`) | `marketing_specialist` | مبنية بالكامل ✅ | **غير مربوطة أصلاً!** ❌ | الكونترولر وAlex يرميان نورا على الـ Fallback العام (`specialist_tool_graph`) ولا يستدعيان `run_marketing_agent`، ولا توجد `stream_marketing_agent` |
| **Tarek** (`research`) | `market_customer_researcher` | **فارغ (`# TODO`)** ❌ | شغال بالـ Fallback العام فقط ⚠️ | لا يوجد أي تنفيذ في مجلده (كل الملفات 5 سطور `# TODO`) ولا يولّد Deliverables متخصصة |
| **Alex** (`orchestrator`) | `cofounder_orchestrator` | مكتمل ✅ | مربوط Sync + Stream ✅ | تفويضه لـ Nora لا يمر عبر `run_marketing_agent`، ولا يمرر `history`/`callbacks` لـ Salma وYoussef وقت التفويض |

---

## 2. التفاصيل الكاملة لكل Agent

### 1) Karim — Sales Specialist (`backend/app/ai/agents/sales/`) ✅
يمثل المعيار المكتمل في المشروع:
- **الهيكل والأدوات:** LangGraph `StateGraph` + حلقة ReAct للأدوات تدمج `SALES_TOOLS` مع `ALL_SHARED_TOOLS` (`rag_tool`, `query_structured_workspace_data`, `web_search_tool`, `database_tool`, `calculator_tool`, `startup_financial_tool`, `write_to_notion_tool`).
- **الربط في `ChatController`:** مربوط عبر `run_sales_agent` في المسار المتزامن (`/send`) و`stream_sales_agent` في البث الحي (`/stream`) مع تمرير `conversation_history` و`callbacks`.
- **الربط في `Alex` (`supervisor.py`):** يستدعي `run_sales_agent` عند التفويض مع تمرير سياق الشركة والذاكرة.
- **المخرجات الخاصة:** يدعم `deliverable` (فقط عند طلب Playbook)، و`pending_approval` (HITL Gmail)، و`sentiment_analysis`، و`marketplace_upsell`.

---

### 2) Nora — Marketing Specialist (`backend/app/ai/agents/marketing/`) ❌ (مبنية وغير مربوطة)
- **ما هو موجود فعلاً في مجلدها (`marketing/agent.py`, `marketing/tools.py`):**
  - `StateGraph` كامل (`run_marketing_agent` و`marketing_node`).
  - أدوات تسويق متخصصة (`marketing_tools` + `create_marketing_tools` لتقويم المحتوى ونسخ الإعلانات ومراجعة الجودة) مدمجة مع `ALL_SHARED_TOOLS` (بما فيها `write_to_notion_tool` و`query_structured_workspace_data` و`web_search_tool`).
  - استخلاص تلقائي للـ Deliverables (`MARKETING_PLAN` و`SOCIAL_POSTS`) و`follow_up_suggestions`.
- **المشاكل والنواقص:**
  1. **غير مربوطة لا في `ChatController` ولا في `Supervisor`:**
     - في `backend/app/controllers/chat_controller.py` (الأسطر 497–512 و625–643)، لا يوجد فرع لـ `AgentCategory.MARKETING_SPECIALIST`؛ لذلك يتم توجيه نورا إلى الـ Fallback العام (`run_specialist_with_tools` / `stream_specialist_with_tools`).
     - في `backend/app/ai/orchestration/supervisor.py` (الأسطر 183–213)، `delegate_to_specialist` يمرر نورا أيضاً لنداء LLM بسيط دون استدعاء `run_marketing_agent`.
     - النتيجة: كل أدواتها المتخصصة والـ Prompts والـ Deliverables الخاصة بها معطّلة فعلياً في التشغيل.
  2. **لا توجد دالة `stream_marketing_agent`** لبث التوكنات ومراحل الأدوات على غرار `stream_sales_agent`.
  3. **نواقص داخل `marketing/agent.py` نفسه:**
     - `call_marketing_model` (سطر 285) لا تمرر `config: Optional[RunnableConfig]` إلى `ainvoke` (لربط Langfuse callbacks والـ streaming).
     - `get_active_marketing_tools` (سطر 184) لا تتضمن `check_specialist_availability` ولا تُرجع `marketplace_upsell`.
     - `run_marketing_agent` لا تستقبل `custom_instructions` الخاصة بالمستخدم في المساحة، و`follow_up_suggestions` مكتوبة بالعربية فقط بشكل ثابت.

---

### 3) Tarek — Market & Customer Researcher (`backend/app/ai/agents/research/`) ❌ (ملفات فارغة)
- **الوضع الحالي:**
  - الملفات الخمسة داخل `backend/app/ai/agents/research/` (`agent.py`, `tools.py`, `prompts.py`, `config.py`, `schemas.py`) مجرد قوالب Placeholder من 5 سطور تحتوي على `# TODO` فقط دون أي تنفيذ.
  - يعمل حالياً عبر الـ Fallback العام فقط (`run_specialist_with_tools` / `stream_specialist_with_tools` في `ChatController`، ونداء عام في `supervisor.py`) بأدوات `SPECIALIST_SHARED_TOOLS` (`rag_tool`, `query_structured_workspace_data`, `web_search_tool`, `write_to_notion_tool`, `check_specialist_availability`).
- **ما ينقصه:**
  - بناء `research/agent.py`, `prompts.py`, `schemas.py`, `tools.py` لتوليد **Deliverables** متخصصة قابلة للحفظ والعرض في Canvas (مثل: Competitor Comparison Matrix، TAM/SAM/SOM Market Sizing Report، ICP Personas) وربطه في `ChatController` و`Alex`.

---

### 4) Youssef — Pitch Advisor (`backend/app/ai/agents/pitch/`) ⚠️ (قوي داخلياً، ربطه في الكونترولر به أخطاء)
- **ما هو موجود فعلاً داخل `pitch/agent.py`:**
  - يحتوي على `run_pitch_agent` و`stream_pitch_agent` و`pitch_node`.
  - حلقة أدوات (`_run_pitch_tool_loop`) تشمل: `slide_outline_formatter_tool`, `pitch_score_rubric_tool`, `web_search_tool`, `query_structured_workspace_data`, `database_tool`، وآلات Salma الحسابية (`calc_runway_tool`, `calc_unit_economics_tool`).
  - تصنيف ذكي للطلبات (`deck`, `review`, `qna`, `chat`) بالعربية والإنجليزية، وفحص Upsell (`_check_specialist_availability`).
- **المشاكل في الربط (`ChatController` و`Supervisor`) وما ينقصه:**
  1. **الـ Streaming الحقيقي غير مستخدم في `ChatController`:** في `chat_controller.py` (الأسطر 585–603)، `_stream_specialist_agent` يستدعي `run_pitch_agent` المتزامنة ثم يقطع النص يدوياً كل 6 كلمات، متجاهلاً وجود `stream_pitch_agent` الجاهزة!
  2. **لا يتم تمرير تاريخ المحادثة أو الـ Callbacks:** في `chat_controller.py` (الأسطر 472–479 و589–595) وفي `supervisor.py` (الأسطر 150–155)، لا يتم تمرير `conversation_history=lc_history` ولا `callbacks=callbacks`؛ ما يجعل يوسف ينسى الرسائل السابقة داخل نفس الشات.
  3. **أي محادثة عادية تُحفظ كـ Deliverable في قاعدة البيانات:** في `pitch/agent.py` (سطر 1416)، وضع `chat` يرجع `DeliverableDraft` بنوع `"chat_reply"` و`metadata={"is_deliverable": False}`، لكن `_pitch_draft_to_dict` في `chat_controller.py` (سطر 258) يحفظه دائماً في `"deliverable"` بدلاً من اقتصاره على `task in {"deck", "review", "qna"}` كما يفعل `pitch_node`.
  4. **كروت الـ Upsell مفقودة في الكونترولر:** `_pitch_draft_to_dict` يضع `"marketplace_upsell": None` ثابتاً ولا يقرأ `draft.metadata.get("marketplace_upsell")`.
  5. **أدوات ناقصة في `_resolve_pitch_tools()`** (`pitch/agent.py` سطر 1069): لا تتضمن `write_to_notion_tool` (للكتابة المباشرة في Notion من الشات) ولا `rag_tool` كأداة بحث تفاعلية (يعتمد فقط على استرجاع RAG واحد مسبق قبل بدء الحلقة).

---

### 5) Salma — Financial Analyst (`backend/app/ai/agents/finance/`) ⚠️ (مربوطة جيداً مع 3 نواقص)
- **ما هو موجود ومربوط فعلاً:**
  - `StateGraph` حتمي (`run_finance_agent` و`stream_finance_agent`) مربوطان في `chat_controller.py` (الأسطر 482–495 و606–623) مع تمرير `conversation_history`, `callbacks`, `custom_instructions`, و`conversation_id`.
  - محرك حسابات حتمي (`calc_runway`, `calc_unit_economics`, `calc_break_even`, `forecast`) + Guardrails تمنع اختلاق الأرقام.
  - تصدير التقارير المالية لـ Notion (`notion_export.py`) + ترشيح الزملاء (`upsell.py` مربوط مع `marketplace_upsells` في `_finance_response_to_dict`).
- **ما ينقصها مقارنة بـ Karim:**
  1. **عدم قراءة الجداول المنظمة (`query_structured_workspace_data`) أو البحث على الويب (`web_search_tool`):** في `finance/agent.py` (`gather_context` سطر 235)، تسترجع سلمى من `query_workspace_knowledge` فقط. إذا رفع العميل ملف Excel/CSV أو ربط Google Sheet، لا تستطيع سلمى تشغيل استعلامات حسابية/تصفية منظمة عليه مثل كريم وأليكس.
  2. **الكتابة في Notion مقتصرة على Deliverables محفوظة مسبقاً:** `notion_export.py` يصدر آخر تقرير مالي محفوظ في المحادثة عند طلب الحفظ، ولا يدعم إنشاء صفحة Notion حرة مباشرة لملاحظات أو حسابات سريعة كما تفعل أداة `write_to_notion_tool`.
  3. **فجوة في تفويض `Alex` (`supervisor.py` الأسطر 165–181):** لا يمرر لها `conversation_history` ولا `callbacks`، ولا يعيد `marketplace_upsells` أو `questions` ضمن ناتج التفويض.

---

### 6) Alex — AI Cofounder & Supervisor (`backend/app/ai/orchestration/supervisor.py`) ⚠️
- **ما هو موجود:** أدواته شاملة (`rag_tool`, `query_structured_workspace_data`, `web_search_tool`, `write_to_notion_tool`, `check_specialist_availability`, `delegate_to_specialist`)، ومربوط Sync + Stream، ويدعم تعدد كروت الـ Upsell ومنع التخمين السعري.
- **ما ينقصه في التفويض (`delegate_to_specialist`):**
  1. يعتمد على إصلاح ربط **Nora (`run_marketing_agent`)** و**Tarek (`research`)** حتى يفوّض لهما بشكل متخصص بدلاً من النداء العام.
  2. تمرير `conversation_history` (أو ملخص سياق الشات) و`callbacks` إلى Salma وYoussef أثناء التفويض.

---

## 3. خطة العمل المقترحة حسب الأولوية

1. **إصلاح ربط Youssef في `ChatController` و`supervisor.py` (سريع وتأثيره فوري):**
   - تشغيل `stream_pitch_agent` في `_stream_specialist_agent`.
   - تمرير `conversation_history=lc_history` و`callbacks=callbacks`.
   - منع حفظ `chat_reply` كـ Deliverable في `_pitch_draft_to_dict` وتمرير `marketplace_upsell` من `draft.metadata`.
   - إضافة `write_to_notion_tool` إلى `_resolve_pitch_tools()`.
2. **تفعيل وربط Nora (`marketing`):**
   - إضافة `stream_marketing_agent` + دعم `config`/`custom_instructions`/`check_specialist_availability` في `marketing/agent.py`.
   - ربط `AgentCategory.MARKETING_SPECIALIST` في `ChatController` و`supervisor.py` لاستدعاء `run_marketing_agent` و`stream_marketing_agent`.
3. **ترقية Salma (`finance`) بقراءة الجداول المنظمة:**
   - دعم استرجاع/ربط `query_structured_workspace_data` عند وجود `StructuredDataset` في مساحة العمل، وتمرير `marketplace_upsells` في تفويض `Alex`.
4. **بناء Tarek (`research`):**
   - استبدال ملفات `# TODO` في `backend/app/ai/agents/research/` بـ LangGraph حقيقي وDeliverables منظمة (Competitor Matrix / TAM-SAM-SOM / ICP) وربطه في `ChatController` و`supervisor.py`.
