# Rabye Avatar — بوت تيليغرام يردّ التصويرة تحكي

تبعث للبوت **تصويرة** و**vocal**، يرجعلك **فيديو** والتصويرة تحكي بصوتك. الشفايف تمشي مع الكلام، والراس يتحرّك بطبيعة.

- **التليفون ما يخدم شي:** تيليغرام يشيل التصاور والصوت والفيديوهات، والفيديو يتعمل على كرت GPU في [RunPod](https://runpod.io).
- **رخيص وبلاش كارطة حقيقية:**
  - البوت يدور على [Modal](https://modal.com) بالـ CPU برك، وهذا مجاني وما يلزموش كارطة.
  - RunPod تشحنو مسبقًا (حتى بالكريبتو)، ويتحسب كان الوقت اللي يخدم فيه الكرت. فيديو متاع 30 ثانية يكلّف تقريب 0.03 لـ 0.05$.
- **البوت متاعك وحدك:** أول واحد يبعث `/start` يولّي مولاه، وحتى حد آخر ما ينجم يستعملو.

## التركيب (مرة وحدة، من التليفون)

### 1. البوت في تيليغرام
افتح [@BotFather](https://t.me/BotFather) ← `/newbot` ← اختار اسم و username يوفى بـ `bot` ← انسخ الـ **token**.

### 2. Modal (مجاني، بلاش كارطة)
[modal.com](https://modal.com) ← Sign up بـ GitHub ← [Settings ← API Tokens](https://modal.com/settings/tokens) ← **New Token** ← انسخ السطر الكامل اللي فيه `ak-...` و `as-...`.

### 3. RunPod
1. [runpod.io](https://runpod.io) ← Sign up.
2. **Billing** ← اشحن **10$** (بالكارطة ولا بالكريبتو).
3. **Settings ← API Keys ← Create API Key** (الصلاحيات All) ← انسخو.

### 4. GitHub
[Settings ← Secrets and variables ← Actions](https://github.com/rabye87/Krouf/settings/secrets/actions) ← **New repository secret**:

| Name | Value |
|---|---|
| `TELEGRAM_BOT_TOKEN` | الـ token متاع BotFather |
| `MODAL` | سطر Modal الكامل (`modal token set --token-id ak-... --token-secret as-...`) |
| `RUNPOD_API_KEY` | مفتاح RunPod |

### 5. شعّل
**Actions ← deploy ← Run workflow**. أول مرة ياخذ قريب 30 دقيقة، خاطر يبني الـ image متاع الـ GPU. كي يكمّل، يظهر رابط البوت في الملخّص (Summary)، والـ log فيه 3 لقطات من فيديو تجربة.

### 6. استعمل
افتح البوت ← `/start` ← ابعث **تصويرة** ← ابعث **vocal**.

## باش تطلع النتيجة باهية
- **التصويرة:** من القدّام، الوجه كبير وواضح، والفم مسكّر.
- **الصوت:** كلام واضح بلاش موسيقى. الحد الأقصى دقيقتين.
- **فيديو في بلاصة التصويرة (تجريبي):** فيديو قصير ليك (حتى لـ 20 ثانية). يخلّي حركة الراس متاع الفيديو ويبدّل الفم برك.
- `/reset` تفسخ التصويرة، و `/help` تعاود تشوف الشرح.

## الحدود
- البوت ما ينجمش يقرا ملفات أكبر من 20 ميغا، ولا يبعث فيديو أكبر من 50 ميغا (يصغّرو وحدو كان لزم).
- فيديو واحد في نفس الوقت، والكرت يطفى 5 ثواني بعد آخر فيديو باش ما يتصرفش الرصيد.

## كيفاش مبني
| ملف | شنوّة يعمل |
|---|---|
| `bot/modal_app.py` | الـ webhook متاع تيليغرام على Modal (CPU) |
| `bot/handlers.py` | يقرا الرسائل ويقرر شنوّة يعمل |
| `bot/runpod_client.py` | يبعث الخدمة لـ RunPod ويسأل عليها |
| `runpod/handler.py` + `runpod/Dockerfile` | الـ worker على الـ GPU |
| `bot/jobs.py` | يحمّل من تيليغرام، يعمل الفيديو، ويبعثو |
| `bot/render.py` | التحضير بـ ffmpeg والفيديو بالموديل |
| `bot/texts.py` | كلام البوت بالتونسي |
| `.github/workflows/deploy.yml` | يبني الـ image، ويركّب RunPod و Modal، ويربط البوت |
| `.github/workflows/ci.yml` | التستات + فيديو تجربة على CPU |

## الموديل والحقوق
الفيديو يتعمل بـ [ampixa-talkinghead](https://github.com/Ampixa/talkinghead) (Apache-2.0)، وهو مبني على [Ditto](https://github.com/antgroup/ditto-talkinghead) (Apache-2.0) و [LivePortrait](https://github.com/KwaiVGI/LivePortrait) (MIT). كل فيديو يطلع فيه علامة في الـ metadata تقول إنو معمول بالذكاء الاصطناعي.

**استعمل كان وجهك ولا وجوه ناس عطاوك الموافقة.**
