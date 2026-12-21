# Rabye Avatar — بوت تيليغرام يردّ التصويرة تحكي

تبعث للبوت **تصويرة** و**vocal**، يرجعلك **فيديو** والتصويرة تحكي بصوتك. الشفايف تمشي مع الكلام، والراس يتحرّك بطبيعة.

- **التليفون ما يخدم شي:** تيليغرام يشيل التصاور والصوت والفيديوهات، والفيديو يتعمل على كرت GPU في Hugging Face.
- **مجاني 100%، بلاش كارطة:**
  - الـ GPU: [Hugging Face ZeroGPU](https://huggingface.co/docs/hub/spaces-zerogpu). الحساب المجاني يعطيك **5 دقايق GPU كل 24 ساعة**، وهاذي تكفي لعدد من الفيديوهات القصار كل يوم.
  - البوت يدور على [Modal](https://modal.com) بالـ CPU برك (مجاني، بلاش كارطة).
- **البوت متاعك وحدك:** أول واحد يبعث `/start` يولّي مولاه، وحتى حد آخر ما ينجم يستعملو.

## التركيب (مرة وحدة، من التليفون)

### 1. البوت في تيليغرام
افتح [@BotFather](https://t.me/BotFather) ← `/newbot` ← اختار اسم و username يوفى بـ `bot` ← انسخ الـ **token**.

### 2. Modal (مجاني، بلاش كارطة)
[modal.com](https://modal.com) ← Sign up بـ GitHub ← [Settings ← API Tokens](https://modal.com/settings/tokens) ← **New Token** ← انسخ السطر الكامل اللي فيه `ak-...` و `as-...`.

### 3. Hugging Face (مجاني، بلاش كارطة)
1. حساب في [huggingface.co](https://huggingface.co/join)، و**أكّد الإيميل**. باش تنجم تعمل ZeroGPU Space مجاني، لازم الحساب يكون **عمرو أكثر من 30 يوم**.
2. [Settings ← Access Tokens](https://huggingface.co/settings/tokens) ← **Create new token** ← نوع **Write** ← انسخو.

### 4. GitHub
[Settings ← Secrets and variables ← Actions](https://github.com/rabye87/Krouf/settings/secrets/actions) ← **New repository secret**:

| Name | Value |
|---|---|
| `TELEGRAM_BOT_TOKEN` | الـ token متاع BotFather |
| `MODAL` | سطر Modal الكامل (`modal token set --token-id ak-... --token-secret as-...`) |
| `HF_TOKEN` | الـ token متاع Hugging Face (Write) |

### 5. شعّل
**Actions ← deploy ← Run workflow**. أول مرة ياخذ قريب 20 دقيقة، خاطر الـ Space يتبنى. كي يكمّل، يظهر رابط البوت في الملخّص (Summary)، والـ log فيه 3 لقطات من فيديو تجربة.

### 6. استعمل
افتح البوت ← `/start` ← ابعث **تصويرة** ← ابعث **vocal**.

## باش تطلع النتيجة باهية
- **التصويرة:** من القدّام، الوجه كبير وواضح، والفم مسكّر.
- **الصوت:** كلام واضح بلاش موسيقى. الحد الأقصى دقيقتين.
- **فيديو في بلاصة التصويرة (تجريبي):** فيديو قصير ليك (حتى لـ 20 ثانية). يخلّي حركة الراس متاع الفيديو ويبدّل الفم برك.
- `/reset` تفسخ التصويرة، و `/help` تعاود تشوف الشرح.

## الحدود
- البوت ما ينجمش يقرا ملفات أكبر من 20 ميغا، ولا يبعث فيديو أكبر من 50 ميغا (يصغّرو وحدو كان لزم).
- فيديو واحد في نفس الوقت.
- الـ GPU المجاني: 5 دقايق كل 24 ساعة (وممكن عدد محدود من المرات في النهار). كي توفى، البوت يقلّك وقتاش ترجع.
- الـ Space المجاني يرقد كي ما يستعملوهش برشا وقت. أول فيديو بعد الرقاد يزيد قريب دقيقة ولا زوز، والبوت يقلّك.

## كيفاش مبني
| ملف | شنوّة يعمل |
|---|---|
| `bot/modal_app.py` | الـ webhook متاع تيليغرام وخدمة التبعيث على Modal (CPU) |
| `bot/handlers.py` | يقرا الرسائل ويقرر شنوّة يعمل |
| `hf_space/app.py` | الـ Space على Hugging Face ZeroGPU: يعمل الفيديو |
| `bot/space_client.py` | يبعث الخدمة للـ Space ويفيّقو كان راقد |
| `bot/jobs.py` | يحمّل من تيليغرام، يعمل الفيديو، ويبعثو |
| `bot/render.py` | التحضير بـ ffmpeg والفيديو بالموديل |
| `bot/texts.py` | كلام البوت بالتونسي |
| `.github/workflows/deploy.yml` | يركّب الـ Space و Modal ويربط البوت |
| `.github/workflows/ci.yml` | التستات + فيديو تجربة بكود الـ Space على CPU |

## الموديل والحقوق
الفيديو يتعمل بـ [ampixa-talkinghead](https://github.com/Ampixa/talkinghead) (Apache-2.0)، وهو مبني على [Ditto](https://github.com/antgroup/ditto-talkinghead) (Apache-2.0) و [LivePortrait](https://github.com/KwaiVGI/LivePortrait) (MIT). كل فيديو يطلع فيه علامة في الـ metadata تقول إنو معمول بالذكاء الاصطناعي.

**استعمل كان وجهك ولا وجوه ناس عطاوك الموافقة.**
