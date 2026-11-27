#  دليل المطور الشامل للعمل على مشروع AgentSquad Enterprise
> **Developer Onboarding & Implementation Guide — Step-by-Step Workflow**

هذا الدليل مخصص لأي ديفيلوبر (AI Engineer, Backend Developer, Frontend Developer) يبدأ العمل على المشروع. يوضح لك الدليل بالتفصيل: كيف تبني الـ Agent الخاص بك، كيف تستخدم الـ RAG، كيف تتعامل مع قاعدة البيانات والـ Backend، وكيف تُخرج API يربط مع Angular.

---

##  فهرس المحتويات
1. [فكرة المشروع ودورة العمل (The Core Flow)](#1-فكرة-المشروع-ودورة-العمل-the-core-flow)
2. [خريطة المجلدات ووظيفة كل ملف](#2-خريطة-المجلدات-ووظيفة-كل-ملف)
3. [خطوات بناء أي Agent جديد خطوة بخطوة](#3-خطوات-بناء-أي-agent-جديد-خطوة-بخطوة)
4. [كيفية استخدام محرك الـ RAG والبحث في ملفات الشركة](#4-كيفية-استخدام-محرك-الـ-rag-والبحث-في-ملفات-الشركة)
5. [كيفية الربط مع قاعدة البيانات (MongoDB & Beanie ODM)](#5-كيفية-الربط-مع-قاعدة-البيانات-mongodb--beanie-odm)
6. [كيفية إخراج وتجهيز الـ API (FastAPI Router)](#6-كيفية-إخراج-وتجهيز-الـ-api-fastapi-router)
7. [كيف يتعامل فرونت إند Angular مع الـ API الناتج](#7-كيف-يتعامل-فرونت-إند-angular-مع-الـ-api-الناتج)
8. [قائمة تشغيل المشروع محلياً لأول مرة (Quickstart Checklist)](#8-قائمة-تشغيل-المشروع-محلياً-لأول-مرة-quickstart-checklist)

---

## 1. فكرة المشروع ودورة العمل (The Core Flow)

نظام المشروع ليس شات بوت عاماً، بل هو **سوق موظفين ذكاء اصطناعي (Marketplace)** مع **مساحة عمل مخصصة لكل موظف (Dedicated 1-on-1 Workspace Channel)**:

```text
[المستخدم يفتح الموقع] 
       │
       ▼
1. صفحة الـ Marketplace ──► يختار الموظف (مثلاً: نورا - Nora التسويق بـ 5$/شهر) ويعمل "Hire"
       │
       ▼
2. صفحة My Employees  ──► يظهر الموظف ضمن فريق الـ Workspace الخاص به
       │
       ▼
3. شات مخصص 1-on-1   ──► يتفتح شات مباشر معه (#dm-nora) مربوط بـ hired_agent_id
       │
       ▼
4. إرسال أمر أو مهمة  ──► الـ Backend يوجه الرسالة مباشرة لنورا (app/ai/agents/marketing/)
       │
       ▼
5. استدعاء الـ RAG    ──► نورا تسترجع ملفات وهوية الشركة من ChromaDB
       │
       ▼
6. إنتاج Deliverable  ──► نورا تنتج مخرجاً منظماً (خطة نمو / سكريبت) يُحفظ في MongoDB
       │
       ▼
7. العرض في Angular   ──► يظهر المخرج كـ Deliverable Card تفاعلية (طلب تعديل / اعتماد / تصدير لـ Notion)
```

---

## 2. خريطة المجلدات ووظيفة كل ملف

### أ. مجلد الـ AI (`backend/app/ai/`)
هنا يعيش منطق الموظفين والأدوات:
* `agents/`: يحتوي على مجلد لكل موظف متخصص (`marketing`, `sales`, `research`, `finance`, `pitch`).
  * `agent.py`: دالة تشغيل الـ Agent والربط مع الموديل (Runnable / Node).
  * `prompts.py`: الـ System Prompts وهوية الموظف وقواعد تنسيق الـ Deliverables.
  * `tools.py`: الأدوات المخصصة لهذا الموظف (مثل أداة توليد جدول المحتوى).
  * `schemas.py`: كلاسات Pydantic لتحديد شكل المخرجات المنظمة (Structured Outputs).
  * `config.py`: إعدادات الموديل (درجة الحرارة Temperature، اسم الموديل، الحد الأقصى للتوكنز).
* `orchestration/`:
  * `routing.py`: الموزع الذي يستقبل `hired_agent_id` من المحادثة ويوجه للـ Agent المعني.
  * `state.py`: هيكل الـ State (تاريخ الرسائل، بيانات الـ Workspace، الـ Deliverable المنشأ).
  * `supervisor.py`: كود أليكس (Alex - AI Cofounder) للشات العام واستشارات البيزنس الشاملة.
* `tools/`: الأدوات المشتركة بين كل الموظفين:
  * `rag_tool.py`: أداة استرجاع سياق ومعلومات الشركة من ChromaDB.
  * `web_search.py`: أداة البحث الحي على الإنترنت.
  * `calculator.py`: أداة الحسابات المالية الدقيقة.
  * `database.py`: أداة قراءة مخرجات وسجلات الشركة السابقة.

### ب. مجلد الـ Backend (`backend/app/`)
* `models/`: جداول MongoDB المبنية بـ Beanie ODM:
  * `agent.py`: `AgentCatalog` (المعروض في الـ Marketplace) و `HiredAgent` (المعينين).
  * `chat.py`: `Conversation` (شات الموظف المعين) و `ChatMessage` (الرسائل).
  * `deliverable.py`: `Deliverable` (المخرجات والخطط المنشأة وحالة اعتمادها ومزامنتها).
  * `memory.py`: `BrandMemory` (حقائق وأهداف وهوية الشركة).
* `rag/`: محرك البحث الدلالي والتقسيم وتوليد الإجابات عبر ChromaDB و MiniLM و BM25.
* `routes/`: الـ Endpoints الخاصة بالـ API:
  * `auth.py`: تسجيل الدخول والـ JWT.
  * `workspaces.py`: إدارة البراندات والـ Workspaces.
  * `agents.py`: استعراض الكتالوج والتعيين (`/catalog`, `/hire`, `/my-workforce`).
  * `data.py` & `nlp.py`: رفع الملفات والبحث في الـ RAG.

---

## 3. خطوات بناء أي Agent جديد خطوة بخطوة

إذا كُلفت بعمل موظف متخصص (مثلاً: نورا التسويق أو كريم المبيعات)، اتبع هذه الخطوات داخل مجلده: `backend/app/ai/agents/{role}/`:

### الخطوة 1: كتابة الـ Prompts في `prompts.py`
حدد شخصية الموظف، ومسؤولياته، وقواعد المخرجات:

```python
# backend/app/ai/agents/marketing/prompts.py

MARKETING_SYSTEM_PROMPT = """You are Nora, the Growth Marketing Specialist at AgentSquad.
Your mission is to craft aggressive, evidence-backed Go-To-Market strategies, 30-day growth sprints, and high-converting acquisition campaigns.

Rules:
1. Always ground your strategy in the brand's target customer and tone provided in the context.
2. Structure your output clearly with phases, timelines, and measurable KPIs.
3. If deliverables are requested, format them using clean Markdown headings.
"""
```

### الخطوة 2: تحديد هيكل المخرجات في `schemas.py`
إذا كان الـ Agent ينتج خطة أو ملفاً، عرف شكله بـ Pydantic:

```python
# backend/app/ai/agents/marketing/schemas.py
from pydantic import BaseModel, Field
from typing import List

class MarketingSprintDeliverable(BaseModel):
    title: str = Field(description="عنوان خطة النمو، مثلاً: 30-Day Growth Sprint")
    objective: str = Field(description="الهدف الاستراتيجي من الخطة")
    phases: List[str] = Field(description="مراحل التنفيذ مقسمة بالأيام")
    kpis: List[str] = Field(description="مؤشرات النجاح القابلة للقياس")
    deliverable_markdown: str = Field(description="المحتوى الكامل للملف بصيغة ماركداون")
```

### الخطوة 3: إعدادات الموديل في `config.py`
```python
# backend/app/ai/agents/marketing/config.py
from pydantic import BaseModel

class MarketingAgentConfig(BaseModel):
    model_name: str = "llama3-70b-8192"  # أو gpt-4o / gemini-1.5-pro
    temperature: float = 0.4             # درجة حرارة معتدلة للإبداع مع الدقة
    max_tokens: int = 4096
```

### الخطوة 4: كتابة دالة التشغيل في `agent.py`
اربط الـ Prompt مع الـ LLM وأداة الـ RAG:

```python
# backend/app/ai/agents/marketing/agent.py
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from app.ai.agents.marketing.prompts import MARKETING_SYSTEM_PROMPT
from app.ai.tools.rag_tool import query_workspace_knowledge

async def run_marketing_agent(user_message: str, workspace_id: str) -> dict:
    # 1. جلب سياق وهوية البراند عبر الـ RAG
    brand_context = query_workspace_knowledge(
        query=user_message,
        workspace_id=workspace_id,
        limit=4
    )

    # 2. بناء الـ Prompt متضمناً سياق البراند
    prompt = ChatPromptTemplate.from_messages([
        ("system", MARKETING_SYSTEM_PROMPT + "\n\nBrand Knowledge Context:\n{context}"),
        ("user", "{input}")
    ])

    # 3. استدعاء الموديل
    llm = ChatGroq(model="llama3-70b-8192", temperature=0.4)
    chain = prompt | llm | StrOutputParser()

    response_text = await chain.ainvoke({
        "context": brand_context,
        "input": user_message
    })

    return {
        "reply": response_text,
        "agent_name": "Nora",
        "category": "marketing"
    }
```

---

## 4. كيفية استخدام محرك الـ RAG والبحث في ملفات الشركة

لدينا بالفعل محرك RAG متكامل في `backend/app/rag/`. لاستخدامه داخل أي أداة أو Agent، استخدم أداة `rag_tool.py`:

```python
# backend/app/ai/tools/rag_tool.py
from app.rag import RAGService

def query_workspace_knowledge(query: str, workspace_id: str, limit: int = 4) -> str:
    """
    تسترجع هذه الدالة أجزاء النصوص الأكثر صلة بسؤال المستخدم من ملفات البراند
    المخزنة في ChromaDB تحت كولكشن workspace_{workspace_id}.
    """
    rag_service = RAGService()
    docs = rag_service.retrieve(question=query, top_k=limit)
    
    if not docs:
        return "لا توجد مستندات مرفوعة لهذا البراند حالياً."
        
    context = "\n---\n".join([
        f"[مصدر: {doc.metadata.get('title', 'ملف')}]: {doc.page_content}"
        for doc in docs
    ])
    return context
```

---

## 5. كيفية الربط مع قاعدة البيانات (MongoDB & Beanie ODM)

كل نماذج الداتابيز ترث من `WorkspaceScopedDocument` لضمان عزل بيانات كل براند عن الآخر. إليك كيف تحفظ الرسائل والـ Deliverables:

```python
from beanie import PydanticObjectId
from app.models.chat import Conversation, ChatMessage
from app.models.deliverable import Deliverable
from app.enums import MessageSender, DeliverableStatus, DeliverableType

async def save_chat_turn(
    workspace_id: str,
    conversation_id: str,
    hired_agent_id: str,
    user_prompt: str,
    agent_reply: str,
    deliverable_title: str = None,
    deliverable_markdown: str = None
):
    ws_id = PydanticObjectId(workspace_id)
    conv_id = PydanticObjectId(conversation_id)
    agent_id = PydanticObjectId(hired_agent_id)

    # 1. حفظ رسالة المستخدم
    await ChatMessage(
        workspace_id=ws_id,
        conversation_id=conv_id,
        sender=MessageSender.USER,
        sender_name="Founder",
        content=user_prompt
    ).insert()

    created_deliverable_ids = []

    # 2. لو الـ Agent أنتج ملف / خطة، احفظها في كولكشن deliverables
    if deliverable_title and deliverable_markdown:
        deliverable = Deliverable(
            workspace_id=ws_id,
            hired_agent_id=agent_id,
            conversation_id=conv_id,
            tracking_code="STRAT-1",
            title=deliverable_title,
            deliverable_type=DeliverableType.MARKETING_PLAN,
            summary="خطة تسويقية تم إنشاؤها بناءً على طلب المستخدم.",
            content_markdown=deliverable_markdown,
            status=DeliverableStatus.DRAFT
        )
        await deliverable.insert()
        created_deliverable_ids.append(deliverable.id)

    # 3. حفظ رد الموظف
    await ChatMessage(
        workspace_id=ws_id,
        conversation_id=conv_id,
        sender=MessageSender.AGENT,
        sender_name="Nora",
        content=agent_reply,
        deliverable_ids=created_deliverable_ids
    ).insert()
```

---

## 6. كيفية إخراج وتجهيز الـ API (FastAPI Router)

يقوم تيم الـ Backend بإنشاء راوتر الشات في `backend/app/routes/chats.py` لربط الشات مع الـ Agent:

```python
# backend/app/routes/chats.py
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from beanie import PydanticObjectId

from app.models.chat import Conversation
from app.models.agent import HiredAgent
from app.ai.agents.marketing.agent import run_marketing_agent

chats_router = APIRouter(prefix="/api/v1/chats", tags=["Chats"])

class SendMessageRequest(BaseModel):
    message: str

@chats_router.post("/{conversation_id}/messages")
async def send_message_to_agent(conversation_id: str, request: SendMessageRequest):
    # 1. جلب المحادثة للتأكد من وجودها ومعرفة الموظف المعين
    conv = await Conversation.get(PydanticObjectId(conversation_id))
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # 2. معرفة بيانات الموظف المعين (هل هي نورا، كريم، طارق...)
    hired = await HiredAgent.get(conv.hired_agent_id)
    if not hired:
        raise HTTPException(status_code=404, detail="Hired agent not found")

    # 3. توجيه الرسالة لدالة الـ Agent حسب دوره
    if hired.category == "marketing_specialist":
        result = await run_marketing_agent(
            user_message=request.message,
            workspace_id=str(conv.workspace_id)
        )
    # elif hired.category == "sales_specialist": ...
    
    return {
        "reply": result["reply"],
        "agent_name": hired.name,
        "conversation_id": conversation_id
    }
```

---

## 7. كيف يتعامل فرونت إند Angular مع الـ API الناتج

لتيم الـ Angular، سيتواصل التطبيق مع الـ Backend عبر المسارات التالية (`http://localhost:8001/api/v1`):

### 1. استعراض الكتالوج والتعيين:
* `GET /api/v1/agents/catalog`: لجلب كروت الـ 6 موظفين وعرضها في صفحة الـ Marketplace.
* `POST /api/v1/agents/hire?workspace_id={id}`: عند الضغط على زر Hire لتعيين الموظف.
* `GET /api/v1/agents/my-workforce/{workspace_id}`: لعرض فريق الـ Workspace المعين في صفحة My Employees.

### 2. الشات المباشر وإرسال الأوامر:
* `POST /api/v1/chats/{conversation_id}/messages`: إرسال رسالة المستخدم واستقبال رد الموظف.
* يستقبل الـ Angular الـ Response الذي يحتوي على الـ Reply والـ `deliverable_ids`.
* إذا وُجد `deliverable_id`، يعرض الفرونت إند بطاقة **Deliverable Card** تفاعلية بأزرار:
  * زر **"طلب تعديل"**: يفتح حقل إضافة فيدباك للشات.
  * زر **"اعتماد"**: يستدعي `POST /api/v1/deliverables/{id}/feedback`.
  * زر **"مزامنة مع Notion"**: يستدعي `POST /api/v1/deliverables/{id}/sync`.

---

## 8. قائمة تشغيل المشروع محلياً لأول مرة (Quickstart Checklist)

لأي ديفيلوبر يشغل المشروع لأول مرة على جهازه:

1. **إعداد ملف المتغيرات البيئية:**
   ```bash
   copy .env.example .env
   ```
   ضع الـ API Key الخاص بك (مثل `GROQ_API_KEY` أو `OPENAI_API_KEY`) داخل `.env`.

2. **تشغيل الداتابيز ومحرك الفكتور عبر Docker:**
   ```bash
   docker compose up mongodb chromadb -d
   ```

3. **تفعيل البيئة الافتراضية وتثبيت مكتبات الـ Backend:**
   ```bash
   python -m venv .venv
   .venv\Scripts\activate       # على ويندوز
   pip install -r backend/requirements.txt
   ```

4. **تغذية قاعدة البيانات بالـ 6 موظفين الرسميين (مرة واحدة فقط):**
   ```bash
   python -m backend.app.db.seed_catalog
   ```

5. **تشغيل سيرفر الـ Backend:**
   ```bash
   uvicorn backend.app.main:app --host 0.0.0.0 --port 8001 --reload
   ```
   * توثيق الـ API التفاعلي (Swagger UI) متاح على: [http://localhost:8001/docs](http://localhost:8001/docs)

6. **تشغيل فرونت إند Angular (في تيرمينال منفصل):**
   ```bash
   cd frontend
   npm install
   npm start
   ```
   * التطبيق يعمل على: [http://localhost:4200](http://localhost:4200)

---

> **نصيحة عامة للتيم:**
> كل موديل وكل أداة معزولة تماماً في مجلدها الخاص. لتفادي التداخل، إذا كنت تعمل على موظف معين، ركز داخل مجلده في `backend/app/ai/agents/{role}/` ولا تعدل في إعدادات زملائك المشتركة دون التنسيق معهم. بالتوفيق يا أبطال!
