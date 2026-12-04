# الدليل الكامل والمنظم لربط Angular بالـ Backend APIs — مشروع Mowuzzuf.ai

> **الجمهور المستهدف:** مطور الـ Frontend (Angular) — هذا المرجع يحتوي على **كل API في الباك إند بلا استثناء** بالشكل الدقيق للـ Request والـ Response، اسم ونوع كل خانة، كيف يظهر في الموقع والأزرار المرتبطة به، الفروقات مع الكود الحالي في الفرونت إند، وشرح مبسط لتدفقات الـ AI Stream والـ HITL Approval لمطور يربط مع ذكاء اصطناعي لأول مرة.

---

## 0. إعدادات الربط الأساسية وقواعد مهمة قبل البدء

- **Base URL في التطوير (`environment.ts`):** `http://localhost:8001/api/v1`
- **Base URL في الإنتاج:** `https://<BACKEND_DOMAIN>/api/v1`
- **Swagger UI التفاعلي للباك إند:** افتح `http://localhost:8001/docs` لتجربة أي Endpoint مباشرة.
- **إجمالي الـ APIs المتاحة في الباك إند: 79 Endpoint موزعة كالتالي:**
  - `System` (2): فحص السيرفر والجذر.
  - `Authentication` (10): التسجيل، الدخول، الخروج، Google OAuth، البروفايل، تغيير الباسورد، تبديل الـ Workspace.
  - `Workspaces & Brand Memory` (8): CRUD للشركات + ذاكرة البراند الثابتة.
  - `Agents & Marketplace` (5): الكتالوج، التوظيف، إدارة الموظفين وتعديل تعليماتهم أو فصلهم.
  - `Knowledge Base & Ingestion` (4): رفع الملفات، عرضها، إعادة التقطيع، الحذف.
  - `NLP & Multi-Tenant RAG` (4): البحث المتجهي، سؤال وجواب RAG، وتقييم الأداء.
  - `Chat Studio & Streaming` (6): المحادثات، الرسائل، الإرسال العادي، والبث اللحظي SSE.
  - `Approval Center (HITL)` (2): قائمة الموافقات المعلقة، والمراجعة/التنفيذ.
  - `Deliverables Hub` (6): المخرجات، التعديل، التصدير `.md`، المزامنة مع Notion، الحذف.
  - `Integrations & Billing` (11): قائمة التكاملات، Gmail & Notion OAuth، الاتصال اليدوي/الفصل، الباقات والفوترة.
  - `Platform Administration & Telemetry` (21): السياسات العامة، تتبع الزيارات، لوحة الأدمن، Global RAG، المستخدمين، السجلات، وتدوير المفاتيح.

### التدفق الصحيح لـ Login vs Register vs Onboarding (إصلاح اللخبطة الحالية!)

> **ليه فيه لخبطة حالياً في الفرونت؟**
> حالياً في الكود الموجود: شاشة `RegisterComponent` تطلب بيانات المستخدم + اسم الشركة، ثم تنادي `register()` (الذي ينشئ الحساب وأول Workspace في الباك إند)، **ثم تنادي `createWorkspace()` مرة ثانية فتصنع شركة مكررة!** وبعدها ترسل المستخدم إلى `/onboarding`، فتطلب منه شاشة `WorkspaceOnboardingComponent` كتابة الإيميل والباسورد واسم الشركة **من أول وجديد** وكأنه لم يسجل!

**الصواب الذي يجب تنفيذه في Angular (ثلاث مسارات واضحة لا تتداخل أبداً):**

```mermaid
flowchart LR
    R["1. /auth/register (حساب جديد + اسم أول شركة)"] -->|"POST /auth/register (ينشئ User + Workspace1 + Alex + JWT)"| O["2. /onboarding (اختياري: تفاصيل البراند + رفع ملفات RAG)"]
    O -->|"PATCH /workspaces/:id + POST /data/upload/:wsId (أو Skip)"| D["3. /employees (لوحة التحكم والشغل)"]
    L["/auth/login (حساب حالي / أدمن)"] -->|"POST /auth/login (يرجع JWT + current_active_workspace_id)"| D
    L -->|"لو role === ADMIN"| A["/admin (لوحة الأدمن)"]
    D -->|"+ New Workspace من /workspaces"| W["POST /workspaces/ + POST /auth/switch-workspace"]
```

1. **شاشة Register (`/auth/register`) — للحساب الجديد فقط:**
   - المستخدم يكتب `full_name`, `email`, `password` + اسم شركته الأولى `workspace_name` و `industry`.
   - تستدعي **`POST /api/v1/auth/register` فقط** (لا تستدعي `createWorkspace` بعدها!).
   - الباك إند ينشئ المستخدم + أول Workspace + توظيف **Alex** مجاناً + يرجع `access_token` (JWT) ومعه `user.current_active_workspace_id`.
   - احفظ التوكن والمستخدم، ثم وجّه المستخدم إلى `/onboarding` لاستكمال ملفات شركته.
2. **شاشة Onboarding (`/onboarding`) — لتجهيز البراند ورفع ملفات الـ RAG فقط:**
   - **ممنوع تطلب هنا Email أو Password أو Name تاني** (المستخدم أصلاً عامل Login ومعاه JWT و `userGuard` سامح له!).
   - وظيفتها فقط:
     - حقول اختيارية لتكملة هوية البراند (`brand_description`, `target_audience`, `website_url`, `brand_tone`) -> تتحفظ بـ **`PATCH /api/v1/workspaces/{current_active_workspace_id}`**.
     - منطقة رفع ملفات البراند (`.pdf`, `.txt`, `.md`) -> تترفع مباشرة بـ **`POST /api/v1/data/upload/{current_active_workspace_id}`**.
     - زر **Skip for now** أو **Launch Workspace** ينقله إلى `/employees`.
3. **شاشة Login (`/auth/login`) — للمستخدم المسجل بالفعل:**
   - تستدعي `POST /api/v1/auth/login` -> يرجع JWT و `current_active_workspace_id`.
   - لو `user.role === 'ADMIN'` يروح لـ `/admin`، ولو `'USER'` يروح مباشرة لـ `/employees` أو `/chat` (ما يروحش لـ `/onboarding` تاني).
4. **صفحة Workspaces (`/workspaces`) — لإنشاء شركة ثانية أو التبديل بين الشركات:**
   - لو مستخدم حالي فتح شركة جديدة عنده براند مختلف: يضغط **+ New Workspace** فتنادي `POST /api/v1/workspaces/`، ثم `POST /api/v1/auth/switch-workspace` لتفعيلها، وبعدها يرفع لها ملفاتها الخاصة في `/knowledge-base`.

---

## 0. إعدادات الربط الأساسية وقواعد مهمة قبل البدء

- **التوثيق بـ JWT (كيف ينشأ ويتحقق في الباك إند):**
  - ينشئ الباك إند توكن **JWT قياسي (`HS256` - RFC 7519)** في `backend/app/core/security.py` عبر `create_access_token()` بصلاحية 24 ساعة (`sub` = User ID، `email`, `iat`, `exp`) ويوقعه بـ `SECRET_KEY`.
  - يعود التوكن أوتوماتيكياً داخل `access_token` من 3 مسارات: `POST /auth/register`، `POST /auth/login`، و `POST /auth/google`.
  - كل API مكتوب أمامه **`[JWT]`** أو **`[ADMIN JWT]`** يتطلب Header:
    `Authorization: Bearer <access_token>`
  - عند رجوع `401 Unauthorized`: امسح التوكن ووجّه إلى `/auth/login`.
  - عند رجوع `403 Forbidden`: اعرض `err.error.detail` في Toast/Banner (قد يكون مستخدم عادي يحاول فتح صفحة أدمن، أو سياسة أمان موقفة للتسجيل/التوظيف).
- **تنبيه حرج على الـ Enums (حالة الأحرف):**
  الباك إند يرجع ويستقبل أغلب الـ Enums بحروف **lowercase** عكس بعض الموديلات الحالية في الفرونت:
  - `AgentCategory`: `"cofounder_orchestrator" | "marketing_specialist" | "sales_specialist" | "market_customer_researcher" | "financial_analyst" | "pitch_advisor"`
  - `AgentStatus`: `"active" | "paused" | "terminated"`
  - `MessageSender`: `"user" | "agent" | "system"` *(الفرونت الحالي يضع `"USER"` و `"AGENT"`)*
  - `DeliverableType`: `"marketing_plan" | "social_posts" | "pitch_deck" | "competitor_research" | "financial_model" | "sales_playbook" | "document"`
  - `DeliverableStatus`: `"draft" | "needs_work" | "approved" | "synced_to_integration"`
  - `IntegrationType`: `"gmail" | "notion" | "google_drive" | "whatsapp" | "slack" | "linkedin"`
  - `IntegrationStatus`: `"connected" | "disconnected" | "error"`
  - `PlanType`: `"free" | "pay_as_you_hire" | "scale"`
  - `ApprovalStatus`: `"pending" | "approved" | "edited_and_approved" | "rejected" | "executed" | "failed"`
  - `ExternalActionType`: `"social_media_post" | "email_outreach" | "whatsapp_message" | "sales_call" | "discount_approval" | "campaign_update" | "third_party_integration"`
  - **الاستثناء بـ UPPERCASE هو في Auth و Admin فقط:** `role: "ADMIN" | "USER"` و `event_type: "SIGN_IN" | "REGISTER" | "GOOGLE_AUTH" | "BLOCKED_LOGIN" | "SIGN_OUT"` و `status: "SUCCESS" | "BLOCKED"`.

---

## 1. مسارات النظام وفحص الصحة (`System`)

### 1.1 جذر الـ API — `GET /api/v1/` `[Public]`
- **الشرح:** يرجع بيانات تعريفية بسيطة عن السيرفر والإصدار.
- **Request:** لا يوجد.
- **Response (`200 OK`):**
```json
{
  "project": "Startup Cofounder",
  "environment": "development",
  "version": "1.0.0",
  "documentation": "/docs"
}
```
- **في الموقع:** غير معروض للمستخدم؛ يستخدم فقط للفحص اليدوي أو في شاشة Admin Diagnostics.

### 1.2 فحص حالة السيرفر — `GET /api/v1/health` `[Public]`
- **الشرح:** يتأكد أن خادم FastAPI يعمل وجاهز لاستقبال الطلبات.
- **Response (`200 OK`):**
```json
{
  "status": "healthy",
  "service": "Startup Cofounder"
}
```
- **في الموقع:** يمكن استخدامه لعرض نقطة خضراء صغيرة `API Online` في إعدادات الأدمن.

---

## 2. المصادقة والحساب وجوجل (`Authentication`)

> **تنبيه فروقات حالية في `frontend/src/app/core/services/auth.service.ts`:**
> - دالة `register()` الحالية تتوقع `User` فقط، بينما الباك إند يرجع `TokenResponse` (`{ access_token, token_type, user }`).
> - لا توجد حتى الآن صفحة أو Route في `app.routes.ts` لـ `/auth/google/callback`.

### 2.1 إنشاء حساب جديد — `POST /api/v1/auth/register` `[Public]`
- **الشرح:** يسجل مؤسساً جديداً، وينشئ له أول `Workspace` + اشتراك مجاني + توظيف **Alex** تلقائياً. *(محمي بسياسة الأدمن `allow_public_signup`؛ إذا كانت `false` يرجع `403`).*
- **Request Body:**
```json
{
  "email": "founder@company.com",
  "password": "StrongPassword123",
  "full_name": "Ziad Ahmed",
  "workspace_name": "Daz Apparel",
  "industry": "Fashion E-Commerce",
  "brand_description": "Streetwear brand in MENA"
}
```
  - `email` *(مطلوب، Email)*، `password` *(مطلوب، min 8 chars)*، `full_name` *(مطلوب، min 2 chars)*.
  - `workspace_name`, `industry`, `brand_description` *(اختيارية)*.
- **Response (`201 Created` — `TokenResponse`):**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "user": {
    "id": "67f1a2b3c4d5e6f7a8b9c0d1",
    "email": "founder@company.com",
    "full_name": "Ziad Ahmed",
    "role": "USER",
    "avatar_url": null,
    "is_active": true,
    "is_superuser": false,
    "sign_in_count": 1,
    "current_active_workspace_id": "67f1a2b3c4d5e6f7a8b9c0d2"
  }
}
```
- **في الموقع (`/auth/register`):** حقول الإدخال بالأعلى + زر **Create Account**. بعد النجاح يحفظ `access_token` و `user` ويوجه مباشرة إلى `/workspaces` أو `/onboarding`.

### 2.2 تسجيل الدخول — `POST /api/v1/auth/login` `[Public]`
- **الشرح:** يتحقق من الإيميل (أو اسم المستخدم `admin` لحساب الأدمن) وكلمة المرور، ويرجع JWT.
- **Request Body:**
```json
{
  "email": "founder@company.com",
  "password": "StrongPassword123"
}
```
- **Response (`200 OK`):** نفس هيكل `TokenResponse` بالأعلى. *(لو `role === "ADMIN"` وجّهه إلى `/admin`).*
- **في الموقع (`/auth/login`):** حقول البريد/اسم المستخدم + كلمة المرور + زر **Sign In** + رابط التسجيل + زر Google.

### 2.3 تسجيل الخروج — `POST /api/v1/auth/logout` `[JWT]`
- **الشرح:** يسجل حدث `SIGN_OUT` في سجل الأمان (`AuthActivityLog`) الخاص بالأدمن.
- **Request:** فارغ.
- **Response (`200 OK`):**
```json
{
  "message": "Signed out cleanly."
}
```
- **في الموقع:** عند ضغط زر **Sign Out** في القائمة العلوية، أرسل هذا الطلب أولاً (أو مع `.pipe(catchError(...))`) ثم امسح التوكن محلياً.

### 2.4 الحصول على رابط تسجيل جوجل — `GET /api/v1/auth/google/url` `[Public]`
- **Query Params:** `redirect_uri` *(اختياري — مرر فيه `https://mowuzzufai-8dhn.vercel.app/auth/google/callback`)*.
- **Response (`200 OK`):**
```json
{
  "authorization_url": "https://accounts.google.com/o/oauth2/v2/auth?...",
  "state": "signed_hmac_state",
  "redirect_uri": "https://mowuzzufai-8dhn.vercel.app/auth/google/callback"
}
```
- **في الموقع:** زر **Continue with Google** في شاشة Login/Register يستدعي هذا المسار ويحول المتصفح إلى `authorization_url`.

### 2.5 إتمام الدخول عبر جوجل — `POST /api/v1/auth/google` `[Public]`
- **الشرح:** يستبدل `code` (أو يتحقق من `id_token` لو Google One-Tap) ويُدخل المستخدم أو يسجله لأول مرة تلقائياً.
- **Request Body:**
```json
{
  "code": "4/0AeanS0...",
  "state": "signed_hmac_state",
  "redirect_uri": "https://mowuzzufai-8dhn.vercel.app/auth/google/callback",
  "id_token": null
}
```
- **Response (`200 OK`):** نفس `TokenResponse`.
- **في الموقع (صفحة جديدة مطلوبة `/auth/google/callback`):** تقرأ `code` و `state` من الـ URL Query Params فور فتحها، وترسل هذا الطلب وتُظهر Spinner `"Signing you in with Google..."` ثم توجه للـ Dashboard.
- *(ملاحظة: يوجد أيضاً `GET /api/v1/auth/google/callback?code=&state=` في الباك إند لكنه لاختبار الـ API مباشرة ويرجع JSON، أما في الموقع فالأفضل الاعتماد على صفحة Angular التي تستدعي `POST /api/v1/auth/google`).*

### 2.6 جلب بيانات المستخدم الحالي — `GET /api/v1/auth/me` `[JWT]`
- **الشرح:** يجدد بيانات المستخدم الحالي من السيرفر عند عمل Reload.
- **Response (`200 OK`):** نفس كائن `user` داخل `TokenResponse`.
- **في الموقع:** يُستدعى في `AuthService` عند بدء التشغيل إذا وُجد توكن محفوظ للتأكد من صلاحيته وتحديث `current_active_workspace_id` و `role`.

### 2.7 تعديل الملف الشخصي — `PATCH /api/v1/auth/me` `[JWT]`
- **Request Body:**
```json
{
  "full_name": "Ziad Mansour",
  "avatar_url": "https://..."
}
```
- **Response (`200 OK`):** كائن `UserResponse` المحدث.
- **في الموقع:** داخل Modal/تبويب **Profile Settings** مع حقل الاسم وزر **Save Profile**.

### 2.8 تغيير كلمة المرور — `POST /api/v1/auth/change-password` `[JWT]`
- **Request Body:**
```json
{
  "current_password": "OldPassword123",
  "new_password": "NewStrongPassword456"
}
```
- **Response (`200 OK`):**
```json
{
  "message": "Password updated successfully."
}
```
- **في الموقع:** قسم **Security** في إعدادات الحساب: 3 حقول (`Current Password`, `New Password`, `Confirm Password`) + زر **Update Password**.

### 2.9 تبديل مساحة العمل النشطة — `POST /api/v1/auth/switch-workspace` `[JWT]`
- **Request Body:**
```json
{
  "workspace_id": "67f1a2b3c4d5e6f7a8b9c0d2"
}
```
- **Response (`200 OK`):** كائن `UserResponse` وفيه `current_active_workspace_id` الجديد.
- **في الموقع:** قائمة **Workspace Switcher Dropdown** في الشريط العلوي؛ عند الاختيار يستدعي هذا المسار ثم يحدث قوائم الموظفين والملفات والمحادثات والموافقات.

---

## 3. مساحات العمل والذاكرة المؤسسية (`Workspaces & Brand Memory`)

> **فروقات حالية في `workspace.service.ts`:** دالة `updateActiveWorkspaceDetails` تعدّل محلياً بدون `PATCH` على السيرفر، ومسارات `/memories` و `DELETE /workspaces/{id}` غير مربوطة بعد.

### 3.1 قائمة مساحات العمل — `GET /api/v1/workspaces/` `[JWT]`
- **Response (`200 OK` — Array):**
```json
[
  {
    "id": "67f1a2b3c4d5e6f7a8b9c0d2",
    "owner_id": "67f1a2b3c4d5e6f7a8b9c0d1",
    "name": "Daz Apparel",
    "slug": "daz-apparel-a1b2c3",
    "brand_description": "MENA streetwear brand",
    "industry": "Fashion",
    "target_audience": "Gen-Z urban buyers 18-30",
    "website_url": "https://daz.example.com",
    "brand_tone": "Bold, concise, friendly"
  }
]
```
- **في الموقع (`/workspaces` + Topbar Dropdown):** يعرض كل شركات المستخدم في بطاقات مع زر **Open Workspace** / **Switch**.

### 3.2 إنشاء مساحة عمل — `POST /api/v1/workspaces/` `[JWT]`
- **Request Body:**
```json
{
  "name": "Daz Apparel",
  "brand_description": "MENA streetwear brand",
  "industry": "Fashion",
  "target_audience": "Gen-Z buyers 18-30",
  "website_url": "https://daz.example.com"
}
```
  - `name` *(مطلوب، min 2 chars)* والباقي اختياري.
- **Response (`201 Created`):** كائن `WorkspaceResponse` الجديد (وينشئ معه اشتراك `free` ويوظف `Alex` أوتوماتيكياً).
- **في الموقع (`/workspaces/onboarding` وزر `+ New Workspace`):** فورم خطوة أو خطوتين + زر **Create Brand Workspace**.

### 3.3 جلب تفاصيل مساحة عمل — `GET /api/v1/workspaces/{workspace_id}` `[JWT]`
- **Response (`200 OK`):** كائن `WorkspaceResponse`.

### 3.4 تعديل مساحة عمل — `PATCH /api/v1/workspaces/{workspace_id}` `[JWT]`
- **Request Body (كل الحقول اختيارية، أرسل فقط المتغير):**
```json
{
  "name": "Daz Apparel HQ",
  "brand_description": "Updated description",
  "industry": "E-Commerce",
  "target_audience": "Founders & Youth",
  "website_url": "https://daz.ai",
  "brand_tone": "Professional & Data-Driven"
}
```
- **Response (`200 OK`):** كائن `WorkspaceResponse` المحدث.
- **في الموقع:** فورم **Edit Brand Profile** داخل صفحة `/workspaces` مع زر **Save Changes**.

### 3.5 حذف مساحة عمل — `DELETE /api/v1/workspaces/{workspace_id}` `[JWT]`
- **Response (`200 OK`):**
```json
{
  "message": "Workspace deleted successfully."
}
```
- **في الموقع:** زر **Delete** أحمر على كارد الـ Workspace مع Confirmation Dialog قبل الحذف.

### 3.6 قائمة حقائق الذاكرة المؤسسية — `GET /api/v1/workspaces/{workspace_id}/memories` `[JWT]`
- **الشرح:** حقائق ثابتة (Brand Facts) تُحقن في System Prompt الخاص بكل الوكلاء في كل محادثة.
- **Response (`200 OK` — Array):**
```json
[
  {
    "id": "67f1b...",
    "workspace_id": "67f1a...",
    "title": "Refund & Return Policy",
    "content": "Customers can return unworn items within 14 days with original tags.",
    "category": "guidelines",
    "tags": ["policy", "returns"],
    "created_at": "2026-12-05T00:00:00Z"
  }
]
```
- **في الموقع:** تبويب **Brand Memory** (داخل `/knowledge-base` أو `/workspaces`): يعرضها كبطاقات صغيرة عليها العنوان والـ Category badge والنص.

### 3.7 إضافة حقيقة ذاكرة — `POST /api/v1/workspaces/{workspace_id}/memories` `[JWT]`
- **Request Body:**
```json
{
  "title": "Refund Policy",
  "content": "14-day return window for unworn items.",
  "category": "guidelines",
  "tags": ["policy", "support"]
}
```
  - `title` *(min 2)*، `content` *(min 5)*، `category` *(افتراضي `"brand_context"`، مثل `guidelines`, `pricing`, `icp`)*، `tags` *(اختياري)*.
- **Response (`201 Created`):** كائن `BrandMemoryResponse` بالأعلى.
- **في الموقع:** زر **+ Add Brand Rule** يفتح نموذجاً سريعاً وزر **Save Rule**.

### 3.8 حذف حقيقة ذاكرة — `DELETE /api/v1/workspaces/{workspace_id}/memories/{memory_id}` `[JWT]`
- **Response (`200 OK`):**
```json
{
  "message": "Brand memory deleted successfully."
}
```
- **في الموقع:** أيقونة سلة مهملات على كل بطاقة Brand Memory.

---

## 4. سوق الوكلاء وتوظيف الموظفين (`Agents & Marketplace`)

> **فروقات حالية في `agent.service.ts`:** دوال `updateCustomInstructions` و `decommissionAgent` تحفظ محلياً فقط بدون استدعاء `PATCH`/`DELETE`، كما يجب مراعاة الحقل الجديد `is_enabled` في الكتالوج.

### 4.1 كتالوج الموظفين — `GET /api/v1/agents/catalog` `[Public]`
- **Query Params (اختيارية):** `?category=sales_specialist&source=official&search=karim`
- **Response (`200 OK` — Array):**
```json
[
  {
    "id": "67f1c...",
    "name": "Karim",
    "title": "Sales Specialist & Deal Closer",
    "category": "sales_specialist",
    "source": "official",
    "avatar_url": "https://...",
    "short_bio": "Crafts cold outreach, handles objections, and closes B2B leads.",
    "rating": 4.9,
    "reviews_count": 142,
    "is_star_agent": true,
    "is_official": true,
    "built_by": "Mowuzzuf.ai",
    "tags": ["b2b", "outreach", "objections"],
    "monthly_price": 5.0,
    "capabilities": ["sales_playbook", "outreach_email_approval", "objection_handling"],
    "is_enabled": true
  }
]
```
- **في الموقع (`/marketplace` و `/employees`):**
  - شبكة كروت (Cards) مع شريط بحث وفلاتر.
  - **شرط مهم:** لو `is_enabled === false`، اعرض شارة **`Paused by Admin`** وعطّل زر **Hire**.

### 4.2 توظيف موظف جديد — `POST /api/v1/agents/hire?workspace_id={workspace_id}` `[JWT]`
- **Query Param مطلوب:** `workspace_id`
- **Request Body:**
```json
{
  "catalog_id": "67f1c...",
  "custom_instructions": "Always respond in concise Egyptian Arabic for B2B leads."
}
```
- **Response (`201 Created` — `HiredAgentResponse`):**
```json
{
  "id": "67f1d...",
  "workspace_id": "67f1a...",
  "catalog_id": "67f1c...",
  "name": "Karim",
  "title": "Sales Specialist & Deal Closer",
  "category": "sales_specialist",
  "avatar_url": "https://...",
  "status": "active",
  "monthly_price": 5.0,
  "custom_instructions": "Always respond in concise Egyptian Arabic for B2B leads."
}
```
  - *(يخضع لسياسات الأدمن `allow_agent_hiring` و `is_enabled`؛ إذا مرفوض يرجع `403`).*
- **في الموقع:** زر **Hire Specialist ($5/mo)** يفتح Modal لكتابة تعليمات أولية اختيارية ثم **Confirm Hire**، وبعدها يعيد تحديث الفوترة.

### 4.3 قائمة فريق عملي الحالي — `GET /api/v1/agents/my-workforce/{workspace_id}` `[JWT]`
- **Response (`200 OK`):** مصفوفة `HiredAgentResponse[]`.
- **في الموقع (`/employees` + القائمة الجانبية للشات):** يعرض الموظفين النشطين والموقوفين مع أزرار: **Open Chat**، **Customize Instructions**، **Pause / Resume**، و **Terminate** *(إخفاء زر Terminate عند Alex لأنه إجباري في كل Workspace)*.

### 4.4 تعديل تعليمات أو حالة موظف — `PATCH /api/v1/agents/my-workforce/{workspace_id}/{hired_agent_id}` `[JWT]`
- **Request Body:**
```json
{
  "status": "paused",
  "custom_instructions": "Focus on SaaS founders in Saudi Arabia."
}
```
  - `status`: `"active" | "paused" | "terminated"` (اختياري).
  - `custom_instructions`: نص اختياري.
- **Response (`200 OK`):** `HiredAgentResponse` المحدث.
- **في الموقع:** زر Toggle (`Active`/`Paused`) ومودال تعديل التعليمات بـ زر **Save Instructions**.

### 4.5 إنهاء توظيف موظف — `DELETE /api/v1/agents/my-workforce/{workspace_id}/{hired_agent_id}` `[JWT]`
- **Response (`200 OK`):**
```json
{
  "message": "Karim has been removed from the workspace workforce."
}
```
- *(لو حاول حذف Alex يرجع `400 Bad Request`).*
- **في الموقع:** زر **Terminate** مع Dialog تأكيد، وبعده يعيد تحديث `/ops/billing/{workspace_id}`.

---

## 5. قاعدة المعرفة والـ RAG والتقييم (`Knowledge Base & Multi-Tenant RAG`)

> **تحديث الباك إند الأخير:** عند الشات مع أي وكيل، يقرأ النظام أوتوماتيكياً من مستندات الـ Workspace + مستندات الـ Global Agent RAG الخاصة بالوكيل!

### 5.1 رفع وفهرسة ملف — `POST /api/v1/data/upload/{workspace_id}` `[JWT]`
- **Content-Type:** `multipart/form-data`
  - Field `file`: ملف `.pdf` أو `.txt` أو `.md` (بحد أقصى 25MB).
  - Query Params اختيارية: `?chunk_size=500&overlap_size=50`.
- **Response (`200 OK`):**
```json
{
  "signal": "file_uploaded_successfully",
  "file_id": "67f1e...",
  "filename": "Pricing_2027.pdf",
  "file_size_bytes": 245000,
  "chunks_count": 32,
  "chroma_collection_name": "mowuzzuf_rag"
}
```
- **في الموقع (`/knowledge-base`):** صندوق Drag & Drop + زر **Upload File** + شريط تقدم + جدول الملفات.

### 5.2 عرض ملفات قاعدة المعرفة — `GET /api/v1/data/documents/{workspace_id}` `[JWT]`
- **Response (`200 OK` — Array):**
```json
[
  {
    "id": "67f1e...",
    "workspace_id": "67f1a...",
    "filename": "Pricing_2027.pdf",
    "file_size_bytes": 245000,
    "mime_type": "application/pdf",
    "chroma_collection_name": "mowuzzuf_rag",
    "chunks_count": 32,
    "summary": "[Document: Pricing 2027] Enterprise pricing starts at...",
    "created_at": "2026-12-05T00:00:00Z"
  }
]
```
- **في الموقع:** جدول يعرض اسم الملف، الحجم بالميجابايت، عدد الـ Chunks، ملخص أول سطور، وتاريخ الرفع.

### 5.3 إعادة معالجة وتقطيع الملفات — `POST /api/v1/data/process/{workspace_id}` `[JWT]`
- **Request Body:**
```json
{
  "file_id": "67f1e...",
  "chunk_size": 500,
  "overlap_size": 50,
  "do_reset": true
}
```
  *(لو `file_id: null` يعيد فهرسة كل ملفات الـ Workspace).*
- **Response (`200 OK`):**
```json
{
  "signal": "file_processing_successfully",
  "processed_files": 1,
  "total_chunks": 34
}
```
- **في الموقع:** زر **Re-index** بجانب كل ملف، وزر **Rebuild All Index** أعلى الجدول.

### 5.4 حذف ملف وقطعه المتجهة — `DELETE /api/v1/data/documents/{workspace_id}/{file_id}` `[JWT]`
- **Response (`200 OK`):**
```json
{
  "message": "Document and vector embeddings removed successfully.",
  "deleted_chunks": 32
}
```
- **في الموقع:** زر **Delete** على صف الملف.

### 5.5 البحث المتجهي داخل الملفات — `POST /api/v1/nlp/index/search/{workspace_id}` `[JWT]`
- **Request Body:**
```json
{
  "query": "enterprise pricing margin",
  "limit": 5,
  "strategy": "hybrid"
}
```
  *(الاستراتيجيات: `"hybrid"` افتراضياً، `"rerank"`, `"mmr"`, `"similarity"`, `"bm25"`).*
- **Response (`200 OK`):**
```json
{
  "signal": "search_vector_db_successfully",
  "workspace_id": "67f1a...",
  "results": [
    {
      "content": "Starter tier costs $5 per AI employee...",
      "metadata": {
        "workspace_id": "67f1a...",
        "document_id": "67f1e...",
        "title": "Pricing_2027.pdf"
      }
    }
  ]
}
```
- **في الموقع:** شريط بحث سريع داخل صفحة `/knowledge-base` لاختبار المقاطع المسترجعة.

### 5.6 سؤال وجواب مباشر من قاعدة المعرفة — `POST /api/v1/nlp/index/answer/{workspace_id}` `[JWT]`
- **Request Body:**
```json
{
  "question": "What is our refund policy?",
  "limit": 5,
  "strategy": "hybrid"
}
```
- **Response (`200 OK`):**
```json
{
  "signal": "rag_answer_generated_successfully",
  "answer": "Customers can return unworn items within 14 days...",
  "sources": [
    {
      "document_id": "67f1e...",
      "title": "Pricing_2027.pdf",
      "section": "General",
      "source": "...",
      "rerank_score": 0.91,
      "content": "...",
      "metadata": {}
    }
  ],
  "total_sources": 1
}
```
- **في الموقع:** قسم **Ask AI Knowledge Vault** داخل `/knowledge-base`: مربع سؤال + قائمة Strategy + زر **Ask** + عرض الإجابة والمصادر تحتها.

### 5.7 تقييم جودة RAG والوكلاء — `POST /api/v1/nlp/evaluate/{workspace_id}` `[JWT]` و `GET /api/v1/nlp/evaluate/agents/benchmark` `[Public]`
- **`evaluate/{workspace_id}` Request Body:**
```json
{
  "cases": [
    { "question": "What is the pricing?", "expected_keywords": ["$5", "month"] }
  ],
  "strategy": "hybrid",
  "top_k": 4,
  "run_generation": false
}
```
  *(لو `cases: null` يستخدم الحالات الافتراضية).*
- **Response (`evaluate/{workspace_id}`):**
```json
{
  "workspace_id": "67f1a...",
  "strategy": "hybrid",
  "total_cases": 1,
  "hit_rate": 1.0,
  "mrr": 1.0,
  "avg_keyword_coverage": 1.0,
  "total_latency_ms": 145.2,
  "langfuse_logged": true,
  "results": [
    {
      "question": "What is the pricing?",
      "retrieved_chunks": 4,
      "hit": true,
      "mrr": 1.0,
      "keyword_coverage": 1.0,
      "matched_keywords": ["$5", "month"]
    }
  ]
}
```
- **`agents/benchmark` Response (`200 OK`):**
```json
{
  "suite": "sales_agent_karim_benchmark",
  "total_cases": 6,
  "passed_cases": 6,
  "pass_rate": 1.0,
  "total_latency_ms": 12.4,
  "langfuse_logged": true,
  "results": [
    { "id": "case_1", "category": "objection_handling", "passed": true, "latency_ms": 2.1, "details": "..." }
  ]
}
```
- **في الموقع (اختياري في تبويب Admin Diagnostics أو Knowledge Evaluation):** زر **Run RAG Benchmark** يعرض نسب Hit Rate و MRR.

---

## 6. استوديو المحادثات والبث اللحظي (`Chat Studio & Streaming`)

> **فروقات حالية في `chat.service.ts`:**
> 1. الرابط الحالي مكتوب خطأ `/chats` والصحيح **`/chat` (بالمفرد)**.
> 2. لا يوجد ربط حقيقي ولا قارئ **SSE (`fetch` + `ReadableStream`)** ولا رسم لكروت `deliverable`, `approval`, `upsell`, `follow_up_suggestions`.

### 6.1 قائمة المحادثات — `GET /api/v1/chat/{workspace_id}/conversations` `[JWT]`
- **Query Param اختياري:** `?hired_agent_id=67f1d...`
- **Response (`200 OK` — Array):**
```json
[
  {
    "id": "67f2a...",
    "workspace_id": "67f1a...",
    "hired_agent_id": "67f1d...",
    "title": "Q2 Sales Outreach",
    "is_pinned": false,
    "created_at": "2026-12-05T00:00:00Z",
    "updated_at": "2026-12-05T00:05:00Z"
  }
]
```
- **في الموقع (`/chat` Sidebar):** قائمة الثريدات مع فلترة/تجميع تحت كل موظف.

### 6.2 بدء محادثة جديدة — `POST /api/v1/chat/{workspace_id}/conversations` `[JWT]`
- **Request Body:**
```json
{
  "hired_agent_id": "67f1d...",
  "title": "New Strategy Session"
}
```
- **Response (`201 Created`):** كائن `ConversationResponse` بالأعلى.
- **في الموقع:** عند الضغط على اسم موظف أو زر **+ New Chat**.

### 6.3 جلب رسائل محادثة — `GET /api/v1/chat/{workspace_id}/conversations/{conversation_id}/messages` `[JWT]`
- **Response (`200 OK` — Array):**
```json
[
  {
    "id": "67f2b...",
    "conversation_id": "67f2a...",
    "workspace_id": "67f1a...",
    "sender": "agent",
    "sender_name": "Karim",
    "content": "Here is your B2B outreach plan...",
    "thought_process": null,
    "deliverable_ids": ["67f3a..."],
    "metadata": {
      "sentiment_analysis": {
        "sentiment": "curious",
        "buying_intent_score": 0.7,
        "buying_signals": ["Pricing & Investment Inquiry"],
        "recommended_closing_tactic": "Value Demonstration"
      },
      "pending_approval": { "id": "67f4a...", "status": "pending", "destination_platform": "Gmail", "payload": {} },
      "marketplace_upsell": { "agent_name": "Nora", "price": "$5/month", "cta": "Hire Nora from Marketplace" },
      "follow_up_suggestions": ["هل تحب نجهز سكريبت مكالمة الديمو؟"]
    },
    "created_at": "2026-12-05T00:05:00Z"
  }
]
```
- **في الموقع:** يعرض الرسائل؛ وأي رسالة من `sender === "agent"` تقرأ `metadata` لعرض كروت المخرجات/الموافقة/الترشيح بداخلها حتى بعد عمل Refresh للصفحة!

### 6.4 حذف محادثة — `DELETE /api/v1/chat/{workspace_id}/conversations/{conversation_id}` `[JWT]`
- **Response (`200 OK`):** `{"message": "Conversation deleted successfully."}`

### 6.5 إرسال رسالة (رد كامل دفعة واحدة) — `POST /api/v1/chat/{workspace_id}/conversations/{conversation_id}/send` `[JWT]`
- **Request Body:** `{"content": "اكتب خطة مبيعات B2B"}`
- **Response (`200 OK` — `ChatTurnResponse`):**
```json
{
  "user_message": { "id": "...", "sender": "user", "sender_name": "Ziad", "content": "...", "created_at": "..." },
  "assistant_message": { "id": "...", "sender": "agent", "sender_name": "Karim", "content": "...", "deliverable_ids": [], "metadata": {}, "created_at": "..." },
  "deliverable": { "id": "67f3a...", "tracking_code": "SALE-1", "title": "B2B Sales Playbook", "deliverable_type": "sales_playbook", "summary": "...", "content": "..." },
  "pending_approval": { "id": "67f4a...", "status": "pending", "action_type": "email_outreach", "destination_platform": "Gmail", "payload": { "recipient_name": "Sara", "recipient_email": "sara@client.com", "subject": "...", "body": "..." }, "justification": "..." },
  "sentiment_analysis": { "sentiment": "ready_to_buy", "buying_intent_score": 0.95, "buying_signals": ["Immediate Purchase Intent"], "recommended_closing_tactic": "Direct Close" },
  "marketplace_upsell": { "agent_name": "Nora", "price": "$5/month", "cta": "Hire Nora from Marketplace" },
  "follow_up_suggestions": ["هل تحب نجهز سكريبت مكالمة الديمو؟"]
}
```

### 6.6 إرسال رسالة بالبث اللحظي (الموصى به!) — `POST /api/v1/chat/{workspace_id}/conversations/{conversation_id}/stream` `[JWT]`
- **Request Body:** `{"content": "اكتب خطة مبيعات وابعث إيميل لسارة"}`
- **Content-Type للرد:** `text/event-stream` (Server-Sent Events).
- **كيف تشغله في Angular؟**
  لا تستخدم `new EventSource()` (لأنه `GET` فقط ولا يقبل `Authorization` Header). استخدم `fetch()` مع `response.body.getReader()` واقرأ كل بلوك مفصول بـ `\n\n`:
  1. **`event: status`** -> `{"stage": "tool", "tool": "query_workspace_knowledge", "message": "Running query_workspace_knowledge..."}`
     - *في الشاشة:* أظهر سطر الحالة الحي (Live Thinking Badge) فوق مؤشر الكتابة.
  2. **`event: token`** -> `{"text": "الكلمة "}`
     - *في الشاشة:* أضف `text` فوراً لفقاعة رد الوكيل المفتوحة حالياً فيرى المستخدم الكلام يُكتب لحظياً.
  3. **`event: deliverable`** -> نفس كائن `deliverable` في `ChatTurnResponse`.
     - *في الشاشة:* ارسم كارد المخرج برمز التتبع + زر **Open in Deliverables Hub** + زر **Sync to Notion**.
  4. **`event: approval`** -> نفس كائن `pending_approval` في `ChatTurnResponse`.
     - *في الشاشة:* ارسم **Inline Approval Card** بلون مميز فيها تفاصيل الإيميل وأزرار **Approve & Send** / **Edit in Approval Center** / **Reject**.
  5. **`event: upsell`** -> `{"agent_name": "Nora", "price": "$5/month", "cta": "Hire Nora from Marketplace"}`
     - *في الشاشة:* ارسم كارد ترشيح لطيف به زر **Hire Nora ($5/mo)**.
  6. **`event: done`** -> يرجع كائن `ChatTurnResponse` الكامل والنهائي.
     - *في الشاشة:* ثبت الرسالة بالـ ID الرسمي من الداتابيز، واظهر أزرار الاقتراحات السريعة `follow_up_suggestions` تحت صندوق الكتابة، وشارة `sentiment_analysis` (إن وجدت).
  7. **`event: error`** -> `{"status_code": 500, "detail": "..."}` -> أوقف البث واعرض التنبيه.

### 6.7 كارد ترشيح توظيف موظف جديد (`Marketplace Upsell Card`) داخل الشات
- **متى يظهر؟** عندما يسأل المستخدم أي موظف (سواء **Alex** المنسق أو **Karim/Nora/Tarek/Salma**) عن مهمة خارج تخصصه أو تتطلب موظفاً غير معيّن في هذا الـ Workspace. عندها يرجع الباك إند الحقل `marketplace_upsell` في:
  - `event: upsell` أثناء البث المباشر (`/stream`)
  - `done.marketplace_upsell` في نهاية الرد أو في `/send`
  - `message.metadata.marketplace_upsell` عند إعادة فتح المحادثة لاحقاً (`/messages`).
- **شكل البيانات القادمة من الباك إند:**
```json
{
  "agent_name": "Nora",
  "role": "Marketing Specialist",
  "category": "marketing_specialist",
  "price": "$5/month",
  "cta": "Hire Nora from Marketplace"
}
```
- **شكله وتفاعله في Angular (`chat-studio.component`):**
  - ارسم كارد مميز أسفل رسالة الوكيل (مثلاً بإطار بنفسجي/أزرق خفيف وشارة `$5/month`).
  - يعرض: صورة واسم الموظف (`Nora`) + التخصص (`Marketing Specialist`) + السعر (`$5/month`) + زر رئيسي بنص **`{{ upsell.cta }}`**.
  - **ماذا يحدث عند ضغط الزر؟**
    1. لو الموظف أصبح معيّناً بالفعل في `agentService.myWorkforce()` (حسب `category` أو `name`): اعرض زر **`Open Chat with Nora`** بدلاً من التوظيف.
    2. لو غير معيّن: ابحث عن الـ `catalog_id` الخاص به من `agentService.catalog()` (عبر `category` أو `name`)، ونادِ `POST /api/v1/agents/hire?workspace_id={activeWorkspaceId}` مباشرة (أو افتح Modal تأكيد التوظيف)، ثم اعرض Toast نجاح وحوّل زر الكارد إلى **`Hired! Start Chat with Nora`**.

---

## 7. مركز الموافقات البشرية (`Approval Center — HITL`) — قسم جديد مطلوب إضافته!

> **تنبيه حرج:** هذا القسم **غير موجود إطلاقاً في الفرونت إند حالياً** (لا Service ولا Page ولا Route `/approvals` في `app.routes.ts`).
> بدون هذا القسم، أي إيميل يكتبه **Karim** يظل معلقاً `"pending"` ولا يُرسل أبداً!

### كيف يعمل الـ HITL في الباك إند ببساطة؟
1. أثناء الشات، لو المستخدم طلب من الوكيل إرسال إيميل أو نشر بوست مثلاً، الوكيل ينشئ سجل `ApprovalRequest` بحالة `"pending"` ويرجعه في الشات.
2. المستخدم يراجعه (داخل الشات أو في صفحة `/approvals`)، ويختار من 3 أزرار: **موافقة وتنفيذ**، أو **تعديل النص ثم إرسال**، أو **رفض**.
3. بمجرد استدعاء API المراجعة، الباك إند ينفذ الإرسال الحقيقي (مثلاً عبر Gmail OAuth) ويرجع الحالة الجديدة (`"executed"` أو `"rejected"`).

### 7.1 جلب طلبات الموافقة — `GET /api/v1/approvals/{workspace_id}` `[JWT]`
- **Query Param اختياري:** `?status=pending` (`pending | approved | edited_and_approved | rejected | executed | failed`).
- **Response (`200 OK` — Array of `ApprovalResponse`):**
```json
[
  {
    "id": "67f4a...",
    "workspace_id": "67f1a...",
    "proposed_by_employee_id": "67f1d...",
    "proposed_by_name": "Karim",
    "action_type": "email_outreach",
    "destination_platform": "Gmail",
    "proposed_payload": {
      "recipient_name": "Sara",
      "recipient_email": "sara@client.com",
      "subject": "Enterprise Proposal for Client",
      "body": "Hello Sara,\n\nAttached is our custom proposal...",
      "stage": "Initial Contact"
    },
    "justification_reason": "Warm lead ready for outreach",
    "context_summary": "اكتب إيميل عرض لسارة...",
    "status": "pending",
    "founder_modified_payload": null,
    "founder_feedback": null,
    "reviewed_at": null,
    "executed_at": null,
    "execution_result": null,
    "created_at": "2026-12-05T00:05:00Z"
  }
]
```

### 7.2 مراجعة وتنفيذ طلب الموافقة — `POST /api/v1/approvals/{workspace_id}/{approval_id}/review` `[JWT]`
- **Request Body:**
```json
{
  "decision": "edit_and_approve",
  "modified_payload": {
    "recipient_name": "Sara",
    "recipient_email": "sara@client.com",
    "subject": "Custom Enterprise Plan — Daz",
    "body": "Hi Sara, quick tailored follow-up...",
    "stage": "Initial Contact"
  },
  "feedback": "Adjusted tone and subject line"
}
```
  - `decision` *(مطلوب)*: `"approve"` | `"edit_and_approve"` | `"reject"`.
  - `modified_payload`: مطلوب عملياً عند `"edit_and_approve"` (يحتوي على مفاتيح `proposed_payload` بعد تعديلها).
  - `feedback`: ملاحظة اختيارية أو سبب الرفض.
- **Response (`200 OK` — `ApprovalResponse` بعد التنفيذ):**
  - ستجد فيه `status: "executed"` (أو `"rejected"` لو رُفض) و `executed_at`، وحقل `execution_result` مثل:
    `{"dispatched": true, "mode": "live_gmail_oauth2", "sender_email": "founder@company.com", "gmail_message_id": "..."}`
    أو لو Gmail غير مربوط: `{"dispatched": false, "requires_integration_setup": true, "note": "..."}`.

### الشكل المطلوب في الموقع (`/approvals` + Sidebar Badge):
1. أضف رابط **Approval Center** في الـ Sidebar مع رقم أحمر/برتقالي يوضح عدد الطلبات بحالة `pending`.
2. أضف تبويبات أعلى الصفحة: `Pending` | `Executed` | `Rejected` | `All`.
3. **في كل Approval Card:**
   - العنوان: اسم الوكيل (`Karim`) + أيقونة المنصة (`Gmail`) + نوع الإجراء (`email_outreach`) + Badge الحالة.
   - صندوق السبب (`justification_reason`) والسياق (`context_summary`).
   - فورم عرض/تعديل حقول `proposed_payload` (`recipient_name`, `recipient_email`, `subject`, `body`): يظهر للقراءة، وبزر **Edit Payload** يتحول لحقول إدخال.
   - **3 أزرار رئيسية (تظهر عند `status === "pending"`):**
     - **Approve & Send** *(يرسل `decision: "approve"`)*
     - **Save Edits & Send** *(يظهر عند التعديل، يرسل `decision: "edit_and_approve"` مع `modified_payload`)*
     - **Reject** *(يفتح مربع صغير لكتابة سبب الرفض `feedback` ثم يرسل `decision: "reject"`)*
   - بعد التنفيذ: لو `execution_result.requires_integration_setup === true`، أظهر رابطاً فورياً **"Connect Gmail in Integrations Hub"**.

---

## 8. مركز المخرجات (`Deliverables Hub`)

> **فروقات حالية في `deliverable.service.ts`:** يعتمد حالياً على بيانات `mock` ولا ينادي أي مسار من مسارات `/deliverables` الحقيقية.

### 8.1 قائمة المخرجات — `GET /api/v1/deliverables/{workspace_id}` `[JWT]`
- **Query Params اختيارية:** `?type=sales_playbook&status=draft`
- **Response (`200 OK` — Array of `DeliverableResponse`):**
```json
[
  {
    "id": "67f3a...",
    "workspace_id": "67f1a...",
    "hired_agent_id": "67f1d...",
    "conversation_id": "67f2a...",
    "tracking_code": "SALE-1",
    "title": "B2B Sales Playbook & Conversion Engine",
    "deliverable_type": "sales_playbook",
    "summary": "Official Sales Playbook generated for workspace.",
    "content_markdown": "# Playbook\n\n## ICP...",
    "structured_data": { "agent": "Karim", "domain": "sales" },
    "status": "draft",
    "user_feedback": null,
    "synced_integration": null,
    "synced_external_url": null,
    "created_at": "2026-12-05T00:05:00Z",
    "updated_at": "2026-12-05T00:05:00Z"
  }
]
```

### 8.2 تفاصيل مخرج واحد — `GET /api/v1/deliverables/{workspace_id}/{deliverable_id}` `[JWT]`
- **Response (`200 OK`):** كائن `DeliverableResponse`.

### 8.3 تعديل أو اعتماد أو طلب مراجعة مخرج — `PATCH /api/v1/deliverables/{workspace_id}/{deliverable_id}` `[JWT]`
- **Request Body (كل الحقول اختيارية):**
```json
{
  "status": "approved",
  "user_feedback": "Looks great, ready for Notion.",
  "title": "Final Q2 Sales Playbook",
  "content_markdown": "# Updated content..."
}
```
  - `status`: `"draft" | "needs_work" | "approved" | "synced_to_integration"`.
- **Response (`200 OK`):** كائن `DeliverableResponse` المحدث.
- **في الموقع:** داخل صفحة المخرج/الـ Drawer: أزرار **Approve**، **Request Changes (`needs_work`)** مع حقل ملاحظة، و **Edit Content**.

### 8.4 تصدير كملف Markdown — `GET /api/v1/deliverables/{workspace_id}/{deliverable_id}/export` `[JWT]`
- **Response (`200 OK`):** نص Markdown (`Content-Type: text/plain`, `Content-Disposition: attachment; filename="SALE-1.md"`).
- **في الموقع:** زر **Download .md** (يُطلب في Angular بـ `{ responseType: 'blob' }` ويُنزل الملف للمستخدم).

### 8.5 مزامنة مع Notion — `POST /api/v1/deliverables/{workspace_id}/{deliverable_id}/sync-notion` `[JWT]`
- **Request Body:** فارغ.
- **Response (`200 OK`) — حالتان:**
  - عند النجاح:
  ```json
  {
    "synced": true,
    "mode": "live_notion",
    "credential_source": "workspace_integration",
    "page_id": "123e4567-...",
    "url": "https://www.notion.so/...",
    "note": "Deliverable synced to customer Notion workspace."
  }
  ```
  - لو المستخدم لم يربط Notion بعد:
  ```json
  {
    "synced": false,
    "mode": "not_configured",
    "credential_source": "none",
    "requires_integration_setup": true,
    "note": "Connect Notion (API integration token + database_id or parent_page_id) in Integrations to export."
  }
  ```
- **في الموقع:** زر **Sync to Notion**؛ لو رجع `synced: true` اعرض رابط **Open in Notion**؛ لو رجع `requires_integration_setup: true` افتح Alert بزر يوجه لـ `/integrations`.

### 8.6 حذف مخرج — `DELETE /api/v1/deliverables/{workspace_id}/{deliverable_id}` `[JWT]`
- **Response (`200 OK`):** `{"message": "Deliverable deleted successfully."}`

---

## 9. التكاملات الخارجية (OAuth) والفوترة (`Integrations & Billing`)

> **فروقات حالية في `integration.service.ts` و `billing.service.ts`:** كلاهما شغال بـ `mock` كامل حالياً، ولا يوجد كارت **Gmail** أو فلو **OAuth** في صفحة التكاملات، ويجب إضافة صفحتي Callback في `app.routes.ts`.

### 9.1 قائمة التكاملات — `GET /api/v1/ops/integrations/{workspace_id}` `[JWT]`
- **Response (`200 OK` — Array of `IntegrationResponse`):**
```json
[
  {
    "id": "67f5a...",
    "workspace_id": "67f1a...",
    "provider": "gmail",
    "status": "connected",
    "account_name": "founder@company.com",
    "config": { "auth_type": "oauth2" },
    "updated_at": "2026-12-05T00:00:00Z"
  }
]
```

### 9.2 ربط تكامل يدوياً (مثل Notion Token / Slack / WhatsApp) — `POST /api/v1/ops/integrations/{workspace_id}/connect` `[JWT]`
- **Request Body:**
```json
{
  "provider": "slack",
  "account_name": "#growth-alerts",
  "access_token": "xoxb-...",
  "config": { "channel": "growth" }
}
```
  - `provider`: `"gmail" | "notion" | "google_drive" | "whatsapp" | "slack" | "linkedin"`.
- **Response (`200 OK`):** كائن `IntegrationResponse`.

### 9.3 ربط Gmail عبر OAuth 2.0:
1. **`GET /api/v1/ops/integrations/{workspace_id}/gmail/oauth-url?redirect_uri=...`** `[JWT]`
   - مرر `redirect_uri=https://mowuzzufai-8dhn.vercel.app/integrations/gmail/callback`.
   - **Response (`200 OK`):** `{"authorization_url": "https://accounts.google.com/...", "state": "...", "redirect_uri": "..."}` -> افتح `authorization_url`.
2. **صفحة Angular الجديدة `/integrations/gmail/callback`:** تقرأ `code` و `state` وترسل:
   **`POST /api/v1/ops/integrations/{workspace_id}/gmail/oauth-callback`** `[JWT]`
   - **Request Body:**
   ```json
   {
     "code": "4/0A...",
     "state": "...",
     "redirect_uri": "https://mowuzzufai-8dhn.vercel.app/integrations/gmail/callback"
   }
   ```
   - **Response (`200 OK`):** `IntegrationResponse` وفيه `status: "connected"` و `account_name` إيميل الجيميل.
   *(ملاحظة: يوجد أيضاً `GET /api/v1/ops/integrations/gmail/oauth-callback?code=&state=` كمسار Redirect مباشر للباك إند عند الاختبار بدون صفحة فرونت).*

### 9.4 ربط Notion عبر OAuth 2.0:
1. **`GET /api/v1/ops/integrations/{workspace_id}/notion/oauth-url?redirect_uri=...`** `[JWT]`
   - مرر `redirect_uri=https://mowuzzufai-8dhn.vercel.app/integrations/notion/callback`.
   - **Response (`200 OK`):** `{"authorization_url": "https://api.notion.com/v1/oauth/authorize?...", "state": "...", "redirect_uri": "..."}` -> افتح `authorization_url`.
2. **صفحة Angular الجديدة `/integrations/notion/callback`:** تقرأ `code` و `state` وترسل:
   **`POST /api/v1/ops/integrations/{workspace_id}/notion/oauth-callback`** `[JWT]`
   - **Request Body:** `{"code": "...", "state": "...", "redirect_uri": "https://mowuzzufai-8dhn.vercel.app/integrations/notion/callback"}`
   - **Response (`200 OK`):** `IntegrationResponse` بحالة `connected`.
   *(يوجد أيضاً `GET /api/v1/ops/integrations/notion/oauth-callback?code=&state=` لاختبار الباك إند المباشر).*

### 9.5 فصل تكامل — `DELETE /api/v1/ops/integrations/{workspace_id}/{provider}` `[JWT]`
- **Response (`200 OK`):** `{"message": "gmail disconnected cleanly."}`
- **في الموقع (`/integrations`):** شبكة كروت لكل خدمة (`Gmail`, `Notion`, `Google Drive`, `WhatsApp`, `Slack`, `LinkedIn`)؛ لـ Gmail و Notion زر **Connect via OAuth**؛ وللبقية زر **Connect** يفتح مودال إدخال التوكن/الرقم، مع زر **Disconnect** عند الاتصال.

### 9.6 ملخص الفاتورة والباقة — `GET /api/v1/ops/billing/{workspace_id}` `[JWT]`
- **Response (`200 OK`):**
```json
{
  "workspace_id": "67f1a...",
  "plan": "pay_as_you_hire",
  "hired_agents_count": 2,
  "monthly_amount": 5.0,
  "is_active": true,
  "next_billing_date": "2027-01-04T00:00:00Z",
  "line_items": [
    { "agent_id": "67f1d1...", "name": "Alex", "title": "AI Cofounder", "monthly_price": 0.0 },
    { "agent_id": "67f1d2...", "name": "Karim", "title": "Sales Specialist", "monthly_price": 5.0 }
  ]
}
```

### 9.7 تغيير الباقة — `POST /api/v1/ops/billing/{workspace_id}/plan` `[JWT]`
- **Request Body:** `{"plan": "scale"}` (`"free"` | `"pay_as_you_hire"` | `"scale"`).
- **Response (`200 OK`):** نفس هيكل `BillingSummaryResponse` بالأعلى.
- *(ملاحظة: لو اختار `"free"` وعنده أكثر من 2 موظفين نشطين يرجع الباك إند `400 Bad Request` يطلب منه إيقاف/حذف الموظفين الزائدين أولاً).*
- **في الموقع (`/billing`):** بطاقات الباقات الـ 3 مع زر **Select Plan**، وجدول تفصيلي يعرض `line_items` وإجمالي الفاتورة الشهرية `monthly_amount`.

---

## 10. لوحة تحكم الأدمن والسياسات والتتبع (`Platform Admin & Telemetry`)

> **فروقات حالية في `admin.service.ts`:** يعمل كله على `localStorage` حالياً؛ استبدل كل الدوال بـ HTTP Calls على هذه المسارات الـ 19 الحقيقية:

### 10.1 قراءة السياسات العامة وبانر المنصة — `GET /api/v1/admin/controls/public` `[Public]`
- **Response (`200 OK`):**
```json
{
  "maintenance_mode": false,
  "maintenance_message": "Mowuzzuf AI is undergoing scheduled maintenance...",
  "allow_public_signup": true,
  "allow_agent_hiring": true,
  "strict_hitl_enforcement": true,
  "default_seat_price_usd": 5.0,
  "max_vault_storage_mb": 500,
  "announcement_enabled": false,
  "announcement_message": "Platform operating nominally..."
}
```
- **في الموقع (`AppComponent`):** يُستدعى أول ما التطبيق يفتح:
  - لو `maintenance_mode === true` والمستخدم مش Admin -> اعرض شاشة صيانة كاملة بالرسالة `maintenance_message`.
  - لو `announcement_enabled === true` -> اعرض Top Announcement Bar بالرسالة `announcement_message`.
  - لو `allow_public_signup === false` -> عطّل فورم التسجيل في `/auth/register`.

### 10.2 تسجيل زيارة صفحة — `POST /api/v1/admin/telemetry/visit` `[Public]`
- **Request Body:**
```json
{
  "route": "/marketplace",
  "label": "Agent Marketplace",
  "visitor_key": "uuid_stored_in_localStorage"
}
```
- **Response (`200 OK`):**
```json
{
  "route": "/marketplace",
  "label": "Agent Marketplace",
  "views": 145,
  "unique_visitors": 62
}
```
- **في الموقع:** اربطه في `AppComponent` مع `Router.events` عند `NavigationEnd`.

### 10.3 نظرة عامة للأدمن — `GET /api/v1/admin/overview` `[ADMIN JWT]`
- **Response (`200 OK`):**
```json
{
  "total_users": 24,
  "active_users": 22,
  "suspended_users": 2,
  "total_sign_ins": 180,
  "blocked_logins": 4,
  "total_page_views": 950,
  "total_unique_visitors": 120,
  "total_agents": 6,
  "enabled_agents": 6,
  "paused_agents": 0,
  "total_hires": 41,
  "total_conversations": 89,
  "total_deliverables": 35,
  "total_workspaces": 28,
  "total_documents": 64,
  "total_global_rag_docs": 12,
  "top_visited_pages": [
    { "id": "...", "route": "/chat", "label": "Chat Studio", "views": 320, "unique_visitors": 40, "updated_at": "..." }
  ],
  "site_controls": { "...": "نفس شكل controls/public" },
  "recent_auth_logs": [ { "id": "...", "email": "...", "full_name": "...", "event_type": "SIGN_IN", "status": "SUCCESS", "ip_address": "...", "device": "...", "detail": "...", "created_at": "..." } ],
  "recent_audit_logs": [ { "id": "...", "actor": "admin", "action": "AGENT_PAUSED", "target": "...", "created_at": "..." } ]
}
```
- **في الموقع (`/admin`):** كروت KPIs الرئيسية + جدول أكثر الصفحات زيارة + آخر أحداث الدخول والـ Audit.

### 10.4 إدارة الوكلاء وإحصائياتهم — `GET /api/v1/admin/agents` `[ADMIN JWT]`
- **Response (`200 OK` — Array):**
```json
[
  {
    "id": "67f1c...",
    "name": "Karim",
    "title": "Sales Specialist & Deal Closer",
    "category": "sales_specialist",
    "source": "official",
    "avatar_url": "https://...",
    "short_bio": "...",
    "monthly_price": 5.0,
    "is_official": true,
    "is_star_agent": true,
    "is_enabled": true,
    "hired_count": 12,
    "active_hires": 10,
    "conversations_count": 34,
    "deliverables_count": 15,
    "global_rag_count": 2,
    "global_rag_files": [
      { "id": "67f6a...", "catalog_id": "67f1c...", "agent_name": "Karim", "filename": "Sales_Bible.pdf", "mime_type": "application/pdf", "size_bytes": 102400, "chunks_count": 18, "uploaded_by": "admin", "created_at": "..." }
    ]
  }
]
```

### 10.5 تشغيل / إيقاف وكيل عالمياً — `PATCH /api/v1/admin/agents/{catalog_id}/toggle` `[ADMIN JWT]`
- **Request Body:** `{"is_enabled": false}`
- **Response (`200 OK`):** كائن `AdminAgentItemResponse` المحدث.
- **في الموقع (`/admin/agents`):** مفتاح Switch لكل وكيل؛ عند إيقافه يُمنع المستخدمون من توظيفه في `/marketplace`.

### 10.6 خزنة Global RAG لكل وكيل (`/admin/agents`):
- **`GET /api/v1/admin/agents/{catalog_id}/rag`** `[ADMIN JWT]` -> مصفوفة `AgentGlobalRagFileResponse[]`.
- **`POST /api/v1/admin/agents/{catalog_id}/rag/upload`** `[ADMIN JWT]` (`FormData` بحقل `file` `.pdf/.txt/.md`) -> يرجع `AgentGlobalRagFileResponse` (`201 Created`).
- **`DELETE /api/v1/admin/agents/{catalog_id}/rag/{doc_id}`** `[ADMIN JWT]` -> يرجع `{"message": "Global agent RAG document removed.", "deleted_chunks": 18}`.
- **في الموقع:** قسم مرفقات لكل وكيل لرفع ملفات Playbooks عامة يقرأها الوكيل تلقائياً عند التحدث مع أي عميل.

### 10.7 إدارة المستخدمين والـ Workspaces (`/admin/users`):
- **`GET /api/v1/admin/users`** `[ADMIN JWT]` -> مصفوفة:
  `{ id, email, full_name, role, is_active, is_superuser, sign_in_count, last_seen_at, created_at, workspaces_count, current_active_workspace_id }`.
- **`POST /api/v1/admin/users`** `[ADMIN JWT]`
  - Request: `{"email": "ops@company.com", "password": "Password123!", "full_name": "Sara Ops", "role": "USER"}`
  - Response (`201 Created`): `AdminUserItemResponse`.
- **`PATCH /api/v1/admin/users/{user_id}/status`** `[ADMIN JWT]`
  - Request: `{"is_active": false}` -> لتعليق أو تفعيل حساب.
- **`PATCH /api/v1/admin/users/{user_id}/role`** `[ADMIN JWT]`
  - Request: `{"role": "ADMIN"}` (`"ADMIN"` | `"USER"`).
- **`DELETE /api/v1/admin/users/{user_id}`** `[ADMIN JWT]`
  - Response: `{"message": "User ... deleted cleanly."}`.
- **`GET /api/v1/admin/workspaces`** `[ADMIN JWT]` -> مصفوفة:
  `{ id, name, industry, owner_id, owner_email, hired_agents_count, documents_count, created_at }`.
- **في الموقع (`/admin/users`):** جدول المستخدمين بأزرار (`Suspend/Activate`, `Switch Role`, `Delete`) + زر `+ Create User` + تبويب جدول `All Workspaces`.

### 10.8 السجلات الأمنية والتدقيق (`/admin/logs`):
- **`GET /api/v1/admin/logs`** `[ADMIN JWT]` -> يرجع `{ auth_logs: [...], page_traffic: [...], audit_logs: [...] }`.
- **`DELETE /api/v1/admin/logs/auth`** `[ADMIN JWT]` -> يرجع `{"message": "Authentication logs cleared.", "deleted_count": 42}`.
- **في الموقع (`/admin/logs`):** 3 تبويبات (`Auth Activity`, `Page Traffic`, `Admin Audit Trail`) + زر **Clear Auth Logs**.

### 10.9 سياسات التحكم في المنصة (`/admin/controls`):
- **`GET /api/v1/admin/controls`** `[ADMIN JWT]` -> نفس شكل `controls/public`.
- **`PUT /api/v1/admin/controls`** `[ADMIN JWT]`
  - **Request Body:**
  ```json
  {
    "maintenance_mode": false,
    "allow_public_signup": true,
    "allow_agent_hiring": true,
    "strict_hitl_enforcement": true,
    "default_seat_price_usd": 5.0,
    "max_vault_storage_mb": 500,
    "announcement_enabled": true,
    "announcement_message": "Welcome to Mowuzzuf v1.0!"
  }
  ```
  - **Response (`200 OK`):** الكائن المحدث.
- **في الموقع (`/admin/controls`):** صفحة Switches و Inputs + زر **Save Site Controls**.

### 10.10 إعدادات النظام وتدوير المفتاح (`/admin/settings`):
- **`GET /api/v1/admin/settings`** `[ADMIN JWT]` -> يرجع:
```json
{
  "default_llm_model": "openai/gpt-oss-120b",
  "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
  "rag_top_k": 5,
  "cosine_threshold": 0.75,
  "log_retention_days": "90 Days",
  "enforce_strong_passwords": true,
  "auto_block_repeated_failures": true,
  "max_failed_login_attempts": 5,
  "master_api_key_masked": "mwz_admin_sys_...a1b2",
  "langfuse_enabled": true,
  "updated_at": "2026-12-05T00:00:00Z"
}
```
- **`PATCH /api/v1/admin/settings`** `[ADMIN JWT]` -> يقبل أي مجموعة من الحقول بالأعلى (ما عدا `master_api_key_masked` و `langfuse_enabled` و `updated_at`) ويرجع الكائن المحدث.
- **`POST /api/v1/admin/settings/rotate-key`** `[ADMIN JWT]`
  - **Response (`200 OK`):**
  ```json
  {
    "master_api_key": "mwz_admin_sys_9f8e7d6c5b4a...",
    "master_api_key_masked": "mwz_admin_sys_...5b4a",
    "rotated_at": "2026-12-05T00:10:00Z"
  }
  ```
  - **مهم في الـ UI (`/admin/settings`):** عند الضغط على زر **Rotate Master API Key** اعرض `master_api_key` الكامل داخل Dialog مع زر **Copy Key** وتنبيه بأنه يظهر **مرة واحدة فقط**!

### 10.11 صفحات الموقع العامة (`Landing`, `How It Works`, `Pricing`, `Marketplace`) — ما هي الـ APIs الخاصة بها؟
هذه الصفحات لا تتطلب تسجيل دخول (Public Routes):
- **صفحات `Landing (/ , /landing)` و `How It Works (/how-it-works)` و `Pricing (/pricing)`:**
  - المحتوى التسويقي والـ Copy فيها ثابت (Static)، **لكن يجب أن تستدعي 3 APIs عامة فقط:**
    1. **`GET /api/v1/admin/controls/public`**: لعرض بانر الإعلانات العلوي (`announcement_enabled`) أو إظهار شاشة الصيانة (`maintenance_mode`) عند تفعيلها من الأدمن.
    2. **`POST /api/v1/admin/telemetry/visit`**: لتسجيل زيارات هذه الصفحات في لوحة الأدمن (`route: "/"`, `"/pricing"`, `"/how-it-works"`).
    3. **`GET /api/v1/agents/catalog`** *(موصى به في قسم فريق العمل بصفحة Landing وفي `/marketplace`)*: بدلاً من ترك المصفوفة ثابتة (`hardcoded`) في `LandingComponent`، اجلب الكتالوج من السيرفر لكي تظهر التعديلات وأي حالة إيقاف `is_enabled: false` بشكل حي ومباشر.
- **صفحة `Marketplace (/marketplace)`:**
  - قبل تسجيل الدخول: تستدعي `GET /api/v1/agents/catalog` + `controls/public` + `telemetry/visit`. عند ضغط **Hire** توجه المستخدم لـ `/auth/login?intent=hire&agent=...`.
  - بعد تسجيل الدخول: تستدعي `POST /api/v1/agents/hire?workspace_id=...` لتوظيف الموظف فوراً داخل الـ Workspace النشط.

---

## 11. ملخص ترتيب التنفيذ المقترح لمطور Angular

1. توحيد الـ Enums في `frontend/src/app/models/*` للـ `lowercase` (عدا `role` و `AuthActivityLog`) وتصحيح مسار `/chat` في `ChatService` وقراءة `TokenResponse` في `AuthService.register()`.
2. إضافة الـ Routes الجديدة في `app.routes.ts`: `/approvals`، `/auth/google/callback`، `/integrations/gmail/callback`، `/integrations/notion/callback`.
3. بناء خدمة وشاشة **Approval Center (`/approvals`)** + كارد الموافقة الفوري داخل الشات.
4. استبدال محاكاة الشات في `ChatService` بـ **`fetch` + `ReadableStream`** على `POST .../stream` لمعالجة الأحداث الـ 7 (`status`, `token`, `deliverable`, `approval`, `upsell`, `done`, `error`).
5. تحويل خدمات `WorkspaceService`, `AgentService`, `DeliverableService`, `IntegrationService`, `BillingService`, و `AdminService` من `mock/localStorage` إلى HTTP Requests حقيقية كما هو موثق بالأعلى.
