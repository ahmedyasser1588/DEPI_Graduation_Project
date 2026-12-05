# دليل رفع مشروع Mowuzzuf.ai على Azure VM (بالطريقة السهلة بـ Docker + HTTPS مجاني)

> **أسرع طريقتين بدون أي تعقيد (اختر واحدة منهم):**
> - **الطريقة الأسهل على الإطلاق (في Azure Cloud Shell):** شغّل السكريبت الذكي `scripts/deploy_azure.sh` — هو لوحده بيكتشف المنطقة المفتوحة ومقاس السيرفر المتاح على اشتراك **Student**، ويعمل الـ VM + الشبكة + البورتات `22/80/443` + 2GB Swap + Docker + Auto-shutdown في أمر واحد!
> - **طريقة التيمبليت الجاهز (Deploy a custom template في Azure Portal):** ارفع ملف `azuredeploy.json` مباشرة داخل **Deploy a custom template** في Azure، واضغط Create — فينشئ لك كل حاجة أوتوماتيك (بما فيها Docker و 2GB Swap و Static IP و DNS مجاني و Auto-shutdown).
>
> *(وبعد ما السيرفر يقوم، تشغّل عليه `docker-compose.prod.yml` + `Caddyfile` بأمر واحد).*

---

## الخطوة 1 (الطريقة السريعة): إنشاء السيرفر أوتوماتيك بتيمبليت أو سكريبت واحد

### الخيار أ — سكريبت ذكي لحسابات Azure for Students (موصى به جداً لو بيقولك مفيش سيرفر متاح!):
1. افتح **Azure Cloud Shell (`>_`)** من الشريط العلوي في https://portal.azure.com (اختر **Bash**).
2. ارفع ملف `scripts/deploy_azure.sh` (من زر Upload في Cloud Shell) أو انسخ محتواه، وشغّله:
```bash
chmod +x deploy_azure.sh
./deploy_azure.sh
```
السكريبت بيجرب تلقائياً كل المناطق المسموحة في اشتراكك لحد ما يلاقي مقاس `4GB/8GB RAM` متاح، وينشئ السيرفر كامل جاهز بالـ Docker والـ Swap والبورتات!

### الخيار ب — باستخدام Custom Template (`azuredeploy.json`):
1. في مربع البحث فوق في https://portal.azure.com اكتب: **`Deploy a custom template`**.
2. اضغط **`Build your own template in the editor`** -> **`Load file`** واختر ملف `azuredeploy.json` من جذر المشروع -> اضغط **Save**.
3. اختر الـ **Resource group** وواحدة من المناطق المسموحة في حسابك (لو طلع لك إن الحجم غير متاح، غيّر `vmSize` من القائمة مثلاً من `Standard_B2ats_v2` إلى `Standard_B2s` أو `Standard_D2s_v3`).
4. اكتب **Admin Password** (12 حرف فأكثر مع رمز ورقم وحرف كبير) -> اضغط **Review + create** -> **Create**.
5. بعد دقيقتين افتح تبويب **Outputs** في صفحة الـ Deployment عشان تاخد `publicIpAddress` و `backendHttpsDomain` جاهزين! *(ولو استخدمت `azuredeploy.json` أو `deploy_azure.sh`، تقدر تدخل على الخطوة 3 فوراً لأن Docker و Swap 2GB بيتسطبوا لوحدهم!).*

---

## الخطوة 1 (الطريقة اليدوية لو حابب تعملها خطوة خطوة)

ادخل على https://portal.azure.com وابحث عن **Virtual machines** -> اضغط **Create** -> **Azure virtual machine**، واضبط الخانات دي:

1. **Basics:**
   - **Subscription:** اختر اشتراكك (`Azure for Students` أو `Free Trial` أو `Pay-As-You-Go`).
   - **Resource group:** اعمل واحد جديد وليكن `mowuzzuf-rg`.
   - **Virtual machine name:** `mowuzzuf-backend-vm`.
   - **Region:** اختر أقرب منطقة لمصر وأرخصها (مثل `Germany West Central` أو `France Central` أو `Sweden Central` أو `East US`).
   - **Image:** `Ubuntu Server 24.04 LTS - x64 Gen2`.
   - **Size:** **`Standard_B2s`** (`2 vCPU, 4 GiB RAM`) — أو `Standard_B2ms` (`8 GiB RAM`) لو رصيدك كبير.
   - **Authentication type:**
     - **SSH public key** (أو **Password** لو حابب تتصل بكلمة سر مباشرة من جهازك، استخدم Password قوي).
     - **Username:** `azureuser`.
2. **Disks:**
   - اختر OS disk size: **`64 GiB`** (Standard SSD `E6` أو `Premium SSD` حسب المتاح، 30GB قليل مع صور Docker و PyTorch).
3. **Networking (مهم جداً!):**
   - في **Public inbound ports** اختر **Allow selected ports** وعلم على الـ 3 دول:
     - `SSH (22)`
     - `HTTP (80)`
     - `HTTPS (443)`
4. **Management -> Auto-shutdown (عشان تحافظ على رصيدك!):**
   - فعّل **Enable auto-shutdown** واختر مثلاً `02:00 AM` بتوقيت القاهرة (`UTC+02:00`) عشان السيرفر يطفي لوحده بالليل لما ما تكونش شغال عليه.
5. اضغط **Review + create** -> **Create** واستنى دقيقة لحد ما السيرفر يتعمل، وبعدها انسخ الـ **Public IP address** بتاعه من صفحة **Overview**.

---

## الخطوة 2: الدخول على السيرفر وتجهيز الـ Swap و Docker (نسخ ولصق!)

افتح PowerShell أو Terminal على جهازك واتصل بالسيرفر:
```bash
ssh azureuser@<AZURE_PUBLIC_IP>
```

أول ما تدخل جوه Ubuntu، نفّذ الأوامر دي بالترتيب:

### 2.1 تفعيل 2 GB Swap (حماية إلزامية لـ PyTorch و RAG مع الرامات 4 GB)
```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

### 2.2 تثبيت Docker و Docker Compose بأمر واحد
```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
newgrp docker
docker --version
docker compose version
```

---

## الخطوة 3: رفع ملفات المشروع على السيرفر

### الطريقة أ (لو الكود على GitHub — الأسرع والأسهل):
```bash
git clone <YOUR_GITHUB_REPO_URL> mowuzzuf
cd mowuzzuf/DEPI_Graduation_Project
```
*(لو الكود في ملفات غير مرفوعة أو Repo خاص، استخدم `git clone https://<USER>:<TOKEN>@github.com/...` أو الطريقة ب بالأسفل).*

### الطريقة ب (لو هترفع المجلد من جهازك مباشرة بـ `scp`):
من PowerShell على جهازك الويندوز (خارج الـ SSH)، ادخل لمجلد المشروع وارفع المجلد (تأكد من تجاهل `node_modules` و `.venv` و `VS` لو كبير):
```powershell
scp -r "c:\Users\IT\Projects\Depi Graduation project\DEPI_Graduation_Project" azureuser@<AZURE_PUBLIC_IP>:~/mowuzzuf
```

---

## الخطوة 4: إنشاء ملف `.env` الإنتاجي وتفعيل HTTPS المجاني بدون شراء دومين!

### حيلة الدومين المجاني لـ HTTPS (`sslip.io`):
بما إن الفرونت إند على Vercel شغال `HTTPS` (`https://mowuzzufai-8dhn.vercel.app`)، لازم الباك إند يكون `HTTPS` برضه.
لو معكش دومين مدفوع، أي IP على Azure تقدر تكتبه بالشكل ده:
**`<AZURE_PUBLIC_IP>.sslip.io`**
(مثال: لو IP السيرفر هو `20.100.50.10`، يبقى الدومين الجاهز فوراً هو **`20.100.50.10.sslip.io`** — وخدمة `sslip.io` بترد بالـ IP أوتوماتيك، و **Caddy** هيطلعله شهادة SSL حقيقية مجاناً!).

على السيرفر داخل مجلد `DEPI_Graduation_Project`، أنشئ ملف `.env`:
```bash
nano .env
```

الصق المحتوى ده وعدّل القيم الخاصة بك (خصوصاً الـ IP، والمفاتيح، وكلمة سر MongoDB و `SECRET_KEY`):
```env
# --- Domain & Environment ---
BACKEND_DOMAIN=<AZURE_PUBLIC_IP>.sslip.io
ENV=production
DEBUG=false
PROJECT_NAME=Mowuzzuf.ai

# --- Security (غيّر القيمتين دول لقيم قوية عشوائية) ---
SECRET_KEY=CHANGE_THIS_TO_A_LONG_RANDOM_64_CHAR_SECRET_STRING
MONGO_INITDB_ROOT_USERNAME=admin
MONGO_INITDB_ROOT_PASSWORD=CHANGE_THIS_STRONG_MONGO_PASS
MONGODB_DB_NAME=startup_cofounder_db

# --- AI & Search Keys ---
GROQ_API_KEY=ضع_مفتاح_Groq_هنا
GOOGLE_API_KEY=ضع_مفتاح_Gemini_لو_متاح
OPENAI_API_KEY=
TAVILY_API_KEY=ضع_مفتاح_Tavily_لو_متاح

# --- Langfuse Observability ---
LANGFUSE_PUBLIC_KEY=ضع_مفتاح_Langfuse_Public_هنا
LANGFUSE_SECRET_KEY=ضع_مفتاح_Langfuse_Secret_هنا
LANGFUSE_HOST=https://cloud.langfuse.com

# --- Google OAuth & Gmail ---
GOOGLE_CLIENT_ID=ضع_Google_Client_ID_هنا
GOOGLE_CLIENT_SECRET=ضع_Google_Client_Secret_هنا
GOOGLE_AUTH_REDIRECT_URI=https://<AZURE_PUBLIC_IP>.sslip.io/api/v1/auth/google/callback
GOOGLE_GMAIL_REDIRECT_URI=https://<AZURE_PUBLIC_IP>.sslip.io/api/v1/ops/integrations/gmail/oauth-callback

# --- Notion OAuth ---
NOTION_CLIENT_ID=ضع_Notion_Client_ID_هنا
NOTION_CLIENT_SECRET=ضع_Notion_Client_Secret_هنا
NOTION_REDIRECT_URI=https://<AZURE_PUBLIC_IP>.sslip.io/api/v1/ops/integrations/notion/oauth-callback
```
*(احفظ الملف بالضغط على `Ctrl + O` ثم `Enter` ثم `Ctrl + X` للخروج).*

---

## الخطوة 5: تشغيل المشروع كله بأمر واحد!

داخل مجلد `DEPI_Graduation_Project`:
```bash
docker compose -f docker-compose.prod.yml up -d --build
```
*(أول مرة هياخد 3–6 دقائق عشان يبني الـ Docker image ويحمّل PyTorch و `sentence-transformers`).*

### للتأكد إن كل حاجة اشتغلت تمام:
1. شوف حالة الكونتينرز:
   ```bash
   docker compose -f docker-compose.prod.yml ps
   ```
   لازم تشوف `mowuzzuf_mongo_prod` و `mowuzzuf_backend_prod` و `mowuzzuf_caddy_prod` حالتهم `Up` و `(healthy)`.
2. راقب لوج الباك إند:
   ```bash
   docker compose -f docker-compose.prod.yml logs -f backend
   ```
3. افتح المتصفح وجرب:
   - `https://<AZURE_PUBLIC_IP>.sslip.io/api/v1/health` -> لازم يرجع `{"status":"healthy",...}` بقفل HTTPS أخضر!
   - `https://<AZURE_PUBLIC_IP>.sslip.io/docs` -> هيفتحلك Swagger UI كامل لكل الـ 79 Endpoint!

---

## الخطوة 6: ربط Vercel و Google و Notion بالدومين الجديد

1. **تحديث الفرونت إند على Vercel:**
   - في ملف `frontend/src/environments/environment.ts` (و `environment.prod.ts` إن وُجد):
     غيّر `apiBaseUrl` إلى:
     `https://<AZURE_PUBLIC_IP>.sslip.io/api/v1`
   - ارفع التعديل على GitHub (Vercel هيحدث الموقع `https://mowuzzufai-8dhn.vercel.app` أوتوماتيك).
   - *(معلومة: دومين فيرسيل `https://mowuzzufai-8dhn.vercel.app` متضاف بالفعل في `CORS_ORIGINS` جوه `backend/app/core/config.py`)*.

2. **تحديث Google Cloud Console (`https://console.cloud.google.com/auth/clients`):**
   - في **Authorised redirect URIs**، أضف اللينكين دول:
     - `https://<AZURE_PUBLIC_IP>.sslip.io/api/v1/auth/google/callback`
     - `https://<AZURE_PUBLIC_IP>.sslip.io/api/v1/ops/integrations/gmail/oauth-callback`

3. **تحديث Notion Developers (`https://app.notion.com/developers/connections`):**
   - في **Redirect URIs**، أضف:
     - `https://<AZURE_PUBLIC_IP>.sslip.io/api/v1/ops/integrations/notion/oauth-callback`

---

## الخطوة 7: أوامر يومية مهمة وتوفير رصيد Azure

- **تحديث الكود بعد أي تعديل جديد:**
  ```bash
  cd ~/mowuzzuf/DEPI_Graduation_Project
  git pull
  docker compose -f docker-compose.prod.yml up -d --build backend
  ```
- **حفظ الرصيد (مهم جداً):**
  - لو مش بتستخدم السيرفر، ادخل Azure Portal -> صفحتك على الـ VM -> اضغط **Stop** لحد ما تبقى الحالة **`Stopped (deallocated)`** (عشان يوقف حساب الساعة).
  - **تنبيه مهم:** لما تعمل Stop وتشغل السيرفر تاني، الـ Public IP ممكن يتغير إلا لو خليته **Static IP** في إعدادات الـ Public IP address على Azure (في Azure اختار `Assignment: Static` عشان الـ IP ما يتغيرش كل مرة تطفيه!).
