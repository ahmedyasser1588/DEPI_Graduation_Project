# دليل شامل لموقع Mowuzzuf.ai (الصفحات، الـ Flow، الصلاحيات، والمكونات)

> هذا الملف يشرح بالتفصيل البنية الكاملة لتطبيق الويب **Mowuzzuf.ai** في مجلد `frontend/`، جميع الصفحات العامة وصفحات المستخدم وصفحات الأدمن، رحلة المستخدم (`User Flow`) والأدمن (`Admin Flow`)، وما تحتويه كل صفحة والخدمات (`Services`) والحراس (`Guards`) التي تربط الموقع ببعضه.

---

## 1. نظرة عامة على بنية الموقع

المشروع يتكون من جزأين رئيسيين داخل مساحة العمل:
- `frontend/` — واجهة أمامية مبنية بـ **Angular 18** (`Standalone Components` + `Signals` + Tailwind CSS)، بنظام تصميم موحّد (`#F8FAFC` خلفية، `#FFFFFF` بطاقات، `#4F46E5` لون أساسي، خط `Inter` و`JetBrains Mono`).
- `backend/` — واجهة الخادم الخلفية (تتكامل خدمات الـ Frontend معها مع وجود Fallback ذكي داخل الذاكرة `In-Memory` عند العمل بدون خادم أو لحفظ حالة التجربة الفورية بدون `localStorage`).

### الهيكلية البصرية الثلاثية للموقع (3 Layouts)
1. **الصفحات العامة (Public Storefront)**: لا تحتاج لتسجيل دخول، تستخدم الشريط العلوي `PublicNavbarComponent` وتذييل `PublicFooterComponent`.
2. **لوحة تحكم المستخدم (User Workspace — `MainLayoutComponent`)**: تضم شريطاً جانبياً (`SidebarComponent`) مخصصاً لعمليات الفريق الافتراضي، وشريطاً علوياً (`NavbarComponent`) به بحث عام وإشعارات وزر `Home` وقائمة حساب المستخدم.
3. **لوحة تحكم الأدمن المنفصلة (Admin Control Plane — `AdminLayoutComponent`)**: معزولة تماماً عن لوحة المستخدم، ولها شريط جانبي وإدارة خاصة بالأدمن فقط مع قائمة خروج وزر `Home`.

---

## 2. الأدوار والصلاحيات (RBAC) والحراس (`Guards`)

| الدور | الحارس (`Guard`) | الصلاحيات والوصول | السلوك عند محاولة الدخول غير المصرح |
| :--- | :--- | :--- | :--- |
| **زائر (`Guest`)** | بدون تسجيل دخول | يتصفح `/`, `/landing`, `/marketplace`, `/how-it-works`, `/pricing`, `/auth/login`, `/auth/register` | عند الضغط على **Hire** أو فتح أي مسار محمي يتم تحويله إلى `/auth/login` مع تنبيه Popup وحفظ وجهته المطلوبة. |
| **مستخدم (`USER`)** | `userGuard` (`core/guards/user.guard.ts`) + `authGuard` | يصل لجميع صفحات مساحة العمل (`/employees`, `/chat`, `/knowledge-base`, `/deliverables`, `/integrations`, `/workspaces`, `/billing`, `/onboarding`) | يُمنع من فتح `/admin/**` عبر `adminGuard` ويُعاد توجيهه إلى `/employees` مع Popup رفض الصلاحية. |
| **أدمن (`ADMIN`)** | `adminGuard` (`core/guards/admin.guard.ts`) | يدخل بحساب مخصص (`admin` / `Admin@123`) ويصل فقط لصفحات الأدمن (`/admin`, `/admin/agents`, `/admin/logs`, `/admin/users`, `/admin/controls`, `/admin/settings`) | يُعاد توجيهه تلقائياً إلى `/admin` إذا حاول فتح مسارات لوحة المستخدم (`MainLayoutComponent`) لضمان الفصل التام. |

> **ملاحظة أمنية في تسجيل الدخول**: لا يُسمح بالدخول عبر نموذج الإيميل وكلمة المرور لأي حساب غير مسجل مسبقاً أو بكلمة مرور خاطئة أو حساب موقوف من الأدمن؛ يظهر فوراً Popup خطأ (`ACTION FAILED`).

---

## 3. خريطة المسارات الكاملة (Routing Map)

```mermaid
flowchart TD
    Visitor["زائر الموقع"] --> Public["الصفحات العامة: Home / Marketplace / How It Works / Pricing"]
    Public -->|"اضغط Hire أو Get Started"| AuthChoice{"هل مسجل دخول؟"}
    AuthChoice -->|"لا"| LoginOrReg["Sign In (/auth/login) أو Register (/auth/register)"]
    AuthChoice -->|"نعم (User)"| UserDash["لوحة المستخدم (/employees)"]

    LoginOrReg -->|"إنشاء حساب جديد (USER)"| Onboard["Workspace Onboarding (/onboarding)"]
    Onboard -->|"رفع ملفات أو تخطي"| UserDash

    LoginOrReg -->|"دخول user مسجل"| UserDash
    LoginOrReg -->|"دخول admin / Admin@123"| AdminDash["لوحة الأدمن المنفصلة (/admin)"]

    subgraph UserDashboard["لوحة المستخدم (MainLayout + userGuard)"]
        UserDash --- Chat["1-on-1 Chat Studio (/chat)"]
        UserDash --- KB["Knowledge Base (/knowledge-base)"]
        UserDash --- Deliv["Deliverables Hub (/deliverables)"]
        UserDash --- Integ["Integrations (/integrations)"]
        UserDash --- Settings["Workspace Settings (/workspaces)"]
        UserDash --- Billing["Billing (/billing)"]
    end

    subgraph AdminDashboard["لوحة الأدمن (AdminLayout + adminGuard)"]
        AdminDash --- AdminAgents["6 Agents & RAG Vault (/admin/agents)"]
        AdminDash --- AdminLogs["Visitors & Auth Logs (/admin/logs)"]
        AdminDash --- AdminUsers["Users & Workspaces (/admin/users)"]
        AdminDash --- AdminControls["Site Controls (/admin/controls)"]
        AdminDash --- AdminSettings["Admin Settings (/admin/settings)"]
    end
```

---

## 4. رحلة التشغيل الكاملة (End-to-End Flow)

### أ) رحلة العميل / المستخدم العادي (User Flow)
1. **الاكتشاف**: يدخل الزائر إلى الصفحة الرئيسية `/` أو سوق الموظفين `/marketplace` أو صفحة الأسعار `/pricing` أو شرح الآلية `/how-it-works`.
2. **منع التعيين قبل التسجيل**: إذا ضغط الزائر على زر `Hire` لأي Agent، يعرض له الموقع Popup تنبيه (`Sign In Required`) ويحوله إلى `/auth/login` مع تمرير معرف الموظف المطلوب (`?returnUrl=/marketplace&intent=hire&agent=...`).
3. **إنشاء الحساب أو الدخول**:
   - إذا أنشأ حساباً عبر `/auth/register` (الاسم، الإيميل، كلمة المرور، اسم الشركة، القطاع، حجم الفريق)، يتم تسجيل الحساب بدور `USER` وتوليد صورة Avatar بالأحرف الأولى من اسمه وإيميله، وإنشاء مساحة العمل، وتوجيهه إلى `/onboarding` (أو استكمال تعيين الموظف إذا كان قادماً من Marketplace).
   - إذا سجل الدخول بحساب موجود من `/auth/login`، يتحقق النظام من تطابق الإيميل وكلمة المرور ومن عدم إيقاف الحساب بواسطة الأدمن.
4. **الإعداد الأولي (`/onboarding`)**: يرفع المستخدم ملفات الشركة التأسيسية (PDF/DOCX/TXT) إلى ChromaDB أو يضغط `Skip` للدخول مباشرة إلى `/employees`.
5. **العمل اليومي داخل مساحة العمل**:
   - يدير فريقه من `/employees` ويفتح المحادثة الفردية لأي موظف عبر `/chat`.
   - يرفع وثائق شركته في `/knowledge-base` ليبقى الذكاء الاصطناعي معتمداً على حقائق الشركة (`RAG`).
   - يراجع ويعتمد أو يطلب تعديل المخرجات (`Deliverables`) من اللوحة الجانبية في `/chat` أو عبر الأرشيف في `/deliverables`.
   - يربط أدوات الشركة الخارجية (Notion, Gmail, Drive, HubSpot, Slack, Webhooks) من `/integrations`.
   - يدير إعدادات الشركة وخطط الفوترة من `/workspaces` و`/billing`.

### ب) رحلة الأدمن (Admin Flow)
1. يفتح `/auth/login` ويسجل الدخول ببيانات الأدمن المخصصة (`admin` / `Admin@123`).
2. يتم توجيهه تلقائياً إلى لوحة تحكم الأدمن المعزولة (`/admin`).
3. يراقب الإحصائيات الحقيقية للزوار، الحسابات المسجلة، محاولات الدخول المرفوضة، وعدد المستخدمين الفعليين لكل واحد من الـ 6 AI Agents.
4. يدخل إلى `/admin/agents` للتحكم في تشغيل/إيقاف أي Agent أو رفع ملفات RAG مخصصة لكل Agent على حدة.
5. يراقب سجلات الدخول (`/admin/logs`)، ويدير الحسابات (`/admin/users`: تفعيل/إيقاف/ترقية/حذف)، ويتحكم في سياسات الموقع العامة (`/admin/controls`: وضع الصيانة، فتح/إغلاق التسجيل، السماح بالتعيين، إعلان أعلى الموقع)، ويغيّر كلمة مروره أو إعدادات الـ RAG من `/admin/settings`.

---

## 5. شرح تفصيلي لكل صفحة في الموقع

### القسم الأول: الصفحات العامة (Public Pages)

#### 1. الصفحة الرئيسية — Landing Page (`/` و`/landing`)
- **الملفات**: `frontend/src/app/features/landing/landing.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - **Hero Section**: العنوان الرئيسي وتسعير `$5/Month per Seat` مع أزرار `Explore Marketplace` و`Watch 2-Min Platform Demo` وشعارات الشركاء.
  - **Meet Your Digital Executive Team**: عرض بطاقات الـ 6 AI Agents التفاعلية (`app-agent-card`) مع رابط `View all` إلى `/marketplace`.
  - **3 Operational Steps**: شرح الخطوات الثلاث لبدء العمل مع الفريق الافتراضي.
  - **Live Deliverable Inspection Console**: عرض تفاعلي لآلية مراجعة المخرجات واعتمادها قبل الإرسال الخارجي (`Human-in-the-Loop`).
  - **Institutional Trust by Design**: ضمانات الأمان وعزل البيانات (`AES-256`، `ChromaDB Tenant Isolation`).

#### 2. سوق الموظفين — Marketplace (`/marketplace`)
- **الملفات**: `frontend/src/app/features/marketplace/marketplace.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - شريط بحث سريع (يدعم اختصار `Ctrl+K` / `Cmd+K`) وتصفية حسب التخصص (`All Roles`, `Sales & Revenue`, `Growth & Marketing`, `Finance & Unit Economics`, `Research & Intelligence`, `Executive & Strategy`) وفرز حسب التقييم أو عدد التشغيلات أو الاسم.
  - بطاقات الـ 6 Agents بتفاصيل المخرجات ومؤشرات الأداء وسعر المقعد الشهري.
  - زر `Hire` محمي بتسجيل الدخول وبسياسات الأدمن (`allowAgentHiring` و`isAgentEnabled` لكل Agent).
  - قسم `Human-in-the-Loop Governance Standard` وزر `Deploy Roster`.

#### 3. كيف يعمل النظام — How It Works (`/how-it-works`)
- **الملفات**: `frontend/src/app/features/how-it-works/how-it-works.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - عرض المراحل الأربع للتشغيل (`Procurement`, `Data Ingestion`, `Direct 1-on-1 Collaborative Studio`, `Review, Authorize & Export`) مع نماذج محاكاة تفاعلية لكل مرحلة.
  - جدول مقارنة معمارية بين الشات بوت التقليدي ونموذج عمل Mowuzzuf.ai.

#### 4. الأسعار والخطط — Pricing (`/pricing`)
- **الملفات**: `frontend/src/app/features/pricing/pricing.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - تبديل الفوترة بين الشهري والسنوي (`Monthly / Annual`).
  - ثلاث خطط رئيسية: `Starter ($0)`, `Pay-as-you-Hire ($5/seat)`, `Enterprise Scale ($49/mo)`.
  - مصفوفة مقارنة شاملة (`Comprehensive Plan Matrix`)، ومقارنة مع الرواتب التقليدية، وقسم الأسئلة الشائعة (`FAQ Accordion`).

---

### القسم الثاني: المصادقة والإعداد الأولي (Auth & Onboarding)

#### 5. تسجيل الدخول — Sign In (`/auth/login`)
- **الملفات**: `frontend/src/app/features/auth/login/login.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - زر `Continue with Google` + نموذج الدخول بالإيميل/اسم المستخدم وكلمة المرور (الحقول تبدأ فارغة تماماً وتدعم دخول الأدمن بكلمة `admin`).
  - تنبيه سياقي عند التحويل من صفحة التعيين (`redirectNotice`).
  - تحقق صارم يمنع الدخول بحساب غير مسجل أو كلمة مرور غير صحيحة أو حساب موقوف من الأدمن، مع إظهار Popup بالنتيجة وتوثيق الحدث في `AdminService`.

#### 6. إنشاء حساب جديد — Register (`/auth/register`)
- **الملفات**: `frontend/src/app/features/auth/register/register.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - حقول: الاسم الكامل، إيميل العمل، كلمة المرور (مع مقياس قوة كلمة المرور)، اسم الشركة، القطاع الصناعي، وحجم الفريق.
  - يخضع لقفل الأدمن (`allowPublicSignup`): إذا أغلق الأدمن التسجيل العام يُرفض الطلب برسالة Popup واضحة.
  - ينشئ الحساب ومساحة العمل تلقائياً ويوجه المستخدم إلى `/onboarding` أو يعيده إلى مسار التعيين الذي أتى منه.

#### 7. الإعداد الأولي لمساحة العمل — Workspace Onboarding (`/onboarding` و`/workspaces/onboarding`)
- **الملفات**: `frontend/src/app/features/workspaces/workspace-onboarding.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - عرض الموظف المحجوز من الـ Marketplace، مع نموذج بيانات المؤسس والشركة، ومنطقة رفع ملفات الشركة التأسيسية (Drag & Drop بصيغ PDF/DOCX/TXT حتى 25MB) أو خيار التخطي إلى `/employees`.

---

### القسم الثالث: صفحات لوحة المستخدم (`MainLayoutComponent`)

#### 8. دليل فريقي الافتراضي — My Workforce Directory (`/employees`)
- **الملفات**: `frontend/src/app/features/employees/employee-list.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - 4 بطاقات إحصائية (عدد الموظفين النشطين + المشرف، الإنفاق الشهري المحسوب، إجمالي المخرجات، نسبة الاعتماد).
  - تبويبات التصفية (`Active`, `On Hold`, `Marketplace Expansion`) وبحث فوري.
  - بطاقات الموظفين المعيّنين مع حالة التنفيذ الحالية، وزر `Open Chat Studio`، ونافذة `Configure Model` لتعديل التعليمات المخصصة لكل موظف.
  - شريط تنبيه `HITL Supervision` لاعتماد المخرجات الجاهزة، وقسم توسيع الفريق لتعيين الموظفين المتبقين.

#### 9. استوديو المحادثة الفردية — 1-on-1 Chat Studio (`/chat` و`/chat/:conversationId`)
- **الملفات**: `frontend/src/app/features/chat/chat-studio.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - شريط علوي لحالة الجلسة (`SESSION ACTIVE`, اسم الموظف، مساحة الـ ChromaDB، زمن الاستجابة).
  - عمود المحادثة (يسار): شريط تبديل سريع بين الموظفين المعيّنين، أوامر `Directives` جاهزة، رسائل المستخدم باسمه وصورته الحقيقية، شريط تتبع التفكير القابل للطي (`ReAct Execution Trace`: `THOUGHT`, `ACTION`, `OBSERVATION`)، ومربع إدخال مع زر إرفاق ملفات من قاعدة المعرفة.
  - لوحة المخرجات الجانبية (يمين): معاينة حية للمخرج بصيغتين (`Doc View` أو `Audit Card` عبر `DeliverableCardComponent`) مع أزرار `Revise`, `Approve`, `Sync to Notion`, و`Export PDF`.

#### 10. قاعدة المعرفة وذاكرة الشركة — Knowledge Base & Memory Vault (`/knowledge-base`)
- **الملفات**: `frontend/src/app/features/knowledge-base/knowledge-base.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - 4 مؤشرات (عدد الوثائق المفهرسة، الـ Chunks المولّدة، مؤشر الهلوسة `0 Incidents`، سعة التخزين المستخدمة من 500MB).
  - منطقة رفع الملفات بالسحب والإفلات (PDF, DOCX, TXT, CSV حتى 25MB) وزر `Force Vector Sync`.
  - لوحة حالة محرك `ChromaDB Engine` (زمن الاستجابة، نموذج الـ Embedding، معمارية الفهرسة).
  - شريط البحث الدلالي الحي (`Query Vectors`)، التصفية حسب نوع الملف والترتيب، وجدول الوثائق مع زر فحص التفاصيل (`Inspect`) وإعادة التحقق.

#### 11. مركز المخرجات — Deliverables Hub (`/deliverables`)
- **الملفات**: `frontend/src/app/features/deliverables/deliverables-hub.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - 4 بطاقات ملخصة (`Total Stored`, `External Syncs`, `Review Pipeline`, `Audit Signature`).
  - تصنيفات (`All Deliverables`, `Sales Playbooks`, `Marketing & Growth Plans`, `Financial Models`, `Market Research`) وبحث وتصفية حسب الحالة (`DRAFT`, `APPROVED`, `NEEDS_WORK`, `SYNCED_TO_INTEGRATION`).
  - جدول المخرجات مع أزرار `Approve`, `Inspect` (يفتح نافذة مراجعة عبر `DeliverableCardComponent`), `Chat` (يفتح المخرج داخل `/chat`), و`Push to Notion` أو `Export / Bulk Sync`.

#### 12. التكاملات الخارجية — Integrations & External Ecosystem (`/integrations`)
- **الملفات**: `frontend/src/app/features/integrations/integrations-hub.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - ملخص أمان الاتصالات (`OAuth 2.0`) وزر `Run Pipeline Health Audit`.
  - بطاقات الربط الست: `Notion`, `Gmail` (يعرض إيميل المستخدم المسجل)، `Drive & Sheets`, `HubSpot / CRM`, `Slack`, و`REST Webhooks` مع أزرار ربط وفصل واختبار المزامنة.
  - جدول سجل المزامنة الفوري (`Synchronous Audit Log`) مع نافذة `Inspect Payload` لعرض JSON.

#### 13. إعدادات مساحة العمل — Workspace Settings (`/workspaces`)
- **الملفات**: `frontend/src/app/features/workspaces/workspace-list.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - 5 تبويبات: `General & Brand` (بيانات الشركة والوصف والقطاع)، `Workspaces` (التبديل بين مساحات العمل أو إنشاء مساحة عمل معزولة جديدة)، `AI Governance` (النموذج الافتراضي ودرجة الحرارة ونبرة العلامة التجارية وضوابط الأمان)، `Billing & Quotas`، و`Security & API` (نسخ وتدوير مفتاح الـ API وعرض المالك الحالي).

#### 14. الفوترة والاشتراكات — Billing (`/billing`)
- **الملفات**: `frontend/src/app/features/billing/billing.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - حساب التكلفة الشهرية الحية حسب الموظفين المعيّنين والخطة المختارة (`FREE`, `PAY_AS_YOU_HIRE`, `SCALE`)، وإمكانية تبديل الخطة فوراً، وجدول الفواتير الشهرية.

---

### القسم الرابع: صفحات لوحة الأدمن المنفصلة (`AdminLayoutComponent`)

#### 15. النظرة العامة للأدمن — Admin Overview (`/admin`)
- **الملفات**: `frontend/src/app/features/admin/admin-overview/admin-overview.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - 5 مؤشرات حقيقية تبدأ من الواقع الفعلي بدون أرقام وهمية (`Site Visitors`, `Registered Users`, `6 AI Agents Active`, `Agent RAG Files`, `Blocked Attempts`).
  - شبكة متابعة الـ 6 AI Agents (عدد المستخدمين الفعليين، المحادثات، ملفات الـ RAG، وتبديل `ACTIVE` / `PAUSED`).
  - أحدث عمليات التسجيل والدخول ومفاتيح التحكم السريعة للموقع.

#### 16. إدارة الـ 6 Agents وملفات الـ RAG — 6 Agents & RAG Vault (`/admin/agents`)
- **الملفات**: `frontend/src/app/features/admin/admin-agents/admin-agents.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - عرض جميع الـ 6 Agents (`Alex`, `Nora`, `Karim`, `Tarek`, `Salma`, `Youssef`) مع أزرار التشغيل/الإيقاف الفردية.
  - رفع ملفات RAG خاصة بكل Agent على حدة (`PDF`, `DOCX`, `TXT`, `CSV` حتى 25MB بالسحب والإفلات أو من الزر المباشر على كل بطاقة) وعرض عدد الـ Chunks وحذف أي ملف.
  - عرض الإحصائيات الحقيقية لاستخدام كل Agent: عدد المستخدمين (`USERS USED`)، التعيينات (`HIRED BY USERS`)، المحادثات (`CHATS / RUNS`)، وقائمة إيميلات المستخدمين الذين تفاعلوا مع هذا الـ Agent.

#### 17. الزوار وسجلات الدخول — Visitors & Auth Logs (`/admin/logs`)
- **الملفات**: `frontend/src/app/features/admin/admin-logs/admin-logs.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - عدادات زيارات غير متضخمة (تستبعد زيارات صفحات الأدمن والأدمن نفسه وتمنع تكرار العد عند التنقل والعودة بين نفس الصفحات).
  - جدول سجل المصادقة الكامل (`SIGN_IN`, `REGISTER`, `GOOGLE_AUTH`, `BLOCKED_LOGIN`, `SIGN_OUT`) مع البحث والتصفية وتصدير CSV ومسح السجل.
  - جدول تفصيلي لحركة الصفحات (`Traffic Breakdown by Page Route`).

#### 18. إدارة المستخدمين ومساحات العمل — Users & Workspaces (`/admin/users`)
- **الملفات**: `frontend/src/app/features/admin/admin-users/admin-users.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - يبدأ بحساب الأدمن المخصص فقط (`admin`) ويُضاف إليه تلقائياً أي مستخدم حقيقي يسجل أو يدخل للموقع.
  - صلاحيات الأدمن على كل حساب: إيقاف/تفعيل (`Suspend` / `Activate` — يمنع دخول الحساب الموقوف)، تغيير الصلاحية (`Make Admin` / `Make User`)، حذف الحساب، أو إضافة مستخدم جديد يدوياً عبر نافذة `Provision Account`.
  - استعراض مساحات العمل المنشأة في النظام.

#### 19. تحكم الموقع والسياسات — Site Controls (`/admin/controls`)
- **الملفات**: `frontend/src/app/features/admin/admin-controls/admin-controls.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - مفاتيح تشغيل وإيقاف حية تنعكس فوراً على كل الموقع: `Maintenance Mode Banner`، `Allow Public Account Registration`، `Enable Agent Marketplace Hiring`، و`Strict Human-in-the-Loop Governance`.
  - إعدادات السعر الافتراضي للمقعد وسعة المخزن وشريط الإعلانات العام، وسجل المراجعة الإداري (`Audit Trail`).

#### 20. إعدادات الأدمن — Admin Settings (`/admin/settings`)
- **الملفات**: `frontend/src/app/features/admin/admin-settings/admin-settings.component.ts` | `.html` | `.css`
- **ما تحتويه الصفحة**:
  - 3 تبويبات: `Admin Account & Password` (تعديل اسم الأدمن ومعرف الدخول وتغيير كلمة المرور)، `AI Runtime & RAG Engine` (نموذج الـ LLM والـ Embedding وTop-K وحد cosine والاحتفاظ بالسجلات)، و`Security & Master Keys` (سياسات الأمان، إظهار/نسخ/تدوير `Master API Key`، تصدير JSON، واستعادة الإعدادات الافتراضية).

---

## 6. الـ 6 AI Agents في المنصة

| الاسم | المعرف (`catalog_id`) | التخصص والدور | السعر الافتراضي |
| :--- | :--- | :--- | :--- |
| **Alex** | `cat_alex_01` | AI Cofounder & Orchestrator (المشرف الاستراتيجي الافتراضي) | مجاني (`$0/mo`) |
| **Nora** | `cat_nora_02` | Growth Marketing Specialist (النمو والتسويق) | `$5/mo` |
| **Karim** | `cat_karim_03` | Deal Closer & Outbound Lead (المبيعات وإغلاق الصفقات) | `$5/mo` |
| **Tarek** | `cat_tarek_04` | Market & Customer Researcher (أبحاث السوق والمنافسين) | `$5/mo` |
| **Salma** | `cat_salma_05` | Financial Analyst & Quant Modeler (النمذجة المالية واقتصاديات الوحدة) | `$5/mo` |
| **Youssef** | `cat_youssef_06` | Pitch Advisor & Storyteller (عروض المستثمرين) | `$5/mo` |

---

## 7. الخدمات الأساسية (`Core Services`) والمكونات المشتركة (`Shared`)

### الخدمات في `frontend/src/app/core/services/`
- `auth.service.ts`: إدارة الجلسة بالذاكرة (`Signals`)، التحقق الصارم من التسجيل وكلمة المرور، حساب الأدمن المخصص (`admin` / `Admin@123`)، وتوليد صورة SVG ديناميكية بالأحرف الأولى.
- `admin.service.ts`: إدارة الـ 6 Agents وملفات الـ RAG الخاصة بكل منها، تتبع الاستخدام الفعلي والزيارات بدون تضخم، سجل الدخول والمستخدمين، سياسات الموقع، وإعدادات النظام.
- `notification.service.ts`: إدارة الـ Popup العالمي (`showSuccess`, `showError`, `showWarning`, `showInfo`) بالتكامل مع `ActionPopupComponent`.
- `agent.service.ts`: كتالوج الـ 6 Agents، توظيفهم في مساحة العمل، وتحديث التعليمات المخصصة.
- `chat.service.ts`: المحادثات، إرسال الرسائل، توليد خطوات التفكير `ReAct` وربطها بالـ RAG، وتوليد المخرجات.
- `deliverable.service.ts`: إدارة المخرجات (`DRAFT`, `NEEDS_WORK`, `APPROVED`, `SYNCED_TO_INTEGRATION`) والمزامنة مع Notion.
- `knowledge.service.ts`: رفع وفهرسة ملفات مساحة العمل والبحث الدلالي `searchKnowledge` / `askRAGQuestion`.
- `integration.service.ts`: ربط وفصل الموصلات الخارجية.
- `workspace.service.ts`: إدارة مساحات العمل وتبديلها وتعديل بياناتها.
- `billing.service.ts`: خطط الاشتراك وحساب التكلفة الشهرية الحية.

### أبرز المكونات المشتركة في `frontend/src/app/shared/`
- `action-popup`: مكون الـ Popup العالمي المثبّت في `app.component.ts` لتأكيد نجاح أو فشل أي إجراء في الموقع.
- `deliverable-card`: بطاقة عرض ومراجعة المخرجات مع أزرار الاعتماد وطلب التعديل.
- `sidebar` و`navbar`: شريط التنقل الجانبي والعلوي الخاص بلوحة المستخدم.
- `helper/`: `agent-card`, `public-navbar`, `public-footer`, `brand-logo`, `google-auth-button`, `back-button`, `workflow-step-card`, و`scroll-reveal.directive`.
