# توز

توز یک ایجنت هوش مصنوعی محلی است که روی لپ‌تاپ لینوکسی، ویندوزی یا مک تو اجرا می‌شود. ظاهر آن همان وب‌اپ گفتگوی تیره و مینیمال است، اما پشت آن یک ایجنت کامل با ابزار، فرمان و اتصال به هر سرور سازگار با OpenAI کار می‌کند.

## امکانات

- اتصال به هر سرور سازگار با OpenAI با نشانی سرور (Base URL)، کلید API و نام مدل. این تنظیمات را از دکمهٔ «تنظیمات» در سایدبار وارد کن یا با متغیرهای محیطی بده.
- ابزارهای ایجنت: اجرای فرمان شل، خواندن، نوشتن و ویرایش فایل، فهرست پوشه، جستجوی متن در فایل‌ها و دریافت صفحهٔ وب.
- نمایش زندهٔ پاسخ و نمایش هر فراخوانی ابزار با ورودی و نتیجه در گفتگو.
- فرمان‌های اسلش با پیشنهاد خودکار در کادر پیام: `/help`، `/models`، `/model`، `/status`، `/tools`، `/workspace`، `/clear`، `/stats`، `/lang`، `/export`.
- فرستادن تصویر در چت: تصویر را در کادر پیام بچسبان (Ctrl+V)، بکش و رها کن یا با دکمهٔ تصویر انتخاب کن. تصویر برای مدل کوچک‌تر می‌شود و فقط در همان پیام به مدل می‌رود؛ در پیام‌های بعدی جای آن یک مسیر کوتاه می‌ماند تا با `view_image` دوباره دیده شود.
- صف پیام با `/q`: پیام بعد از پایان کار ایجنت فرستاده می‌شود. پیام‌های در صف را می‌بینید و تا وقتی نفرستاده نشده‌اند ویرایش یا حذف می‌کنید. اگر وسط کار ایجنت پیام معمولی بفرستید، برنامه تایید می‌گیرد تا همان لحظه به ایجنت برسد یا در صف بماند.
- گفتگوهای ذخیره‌شده در SQLite، تغییر نام و حذف گفتگو، آمار با نمودار.
- بستن کامل برنامه از دکمهٔ «بستن توز» در سایدبار. با این دکمه سرور محلی خاموش می‌شود و کار ایجنت متوقف می‌شود.
- رابط فارسی (راست‌به‌چپ) و انگلیسی (چپ‌به‌راست).

## نصب با یک دستور

روی لینوکس یا macOS:

```bash
curl -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/install.sh | bash
```

روی ویندوز (در cmd یا PowerShell):

```powershell
curl.exe -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/install.ps1 | powershell -NoProfile -ExecutionPolicy Bypass -Command -
```

در PowerShell می‌توانی به‌جای آن از این هم استفاده کنی:

```powershell
irm https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/install.ps1 | iex
```

در PowerShell کلمهٔ `curl` به دستور دیگری اشاره می‌کند؛ پس `curl.exe` بنویس.

پس از نصب، «Toz Agent» در فهرست برنامه‌ها می‌آید: در لینوکس در منوی برنامه‌ها و روی دسکتاپ، در ویندوز در منوی Start، روی دسکتاپ و در فهرست برنامه‌های نصب‌شده، و در مک در Launchpad و Spotlight. با باز کردن آن یا دستور `toz` در ترمینال تازه، برنامه اجرا و مرورگر باز می‌شود.

اگر توز را قبلاً نصب کرده باشی و دستور نصب را دوباره بزنی، فقط توز به‌روز می‌شود و نصب از نو انجام نمی‌شود.

## به‌روزرسانی

پس از نصب، در لینوکس یا macOS (در ویندوز `toz` در cmd) کافی است بزنی:

```bash
toz update
```

یا اسکریپت به‌روزرسانی را مستقیم اجرا کنی.

روی لینوکس یا macOS:

```bash
curl -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/update.sh | bash
```

روی ویندوز (در cmd یا PowerShell):

```powershell
curl.exe -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/update.ps1 | powershell -NoProfile -ExecutionPolicy Bypass -Command -
```

در PowerShell می‌توانی به‌جای آن از این هم استفاده کنی:

```powershell
irm https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/update.ps1 | iex
```

فایل‌های جدید گرفته می‌شوند و وابستگی‌ها دوباره نصب می‌شوند. بعد برنامه را ببند و دوباره باز کن.

## حذف

پس از نصب، در لینوکس یا macOS بزن `toz uninstall` و در ویندوز `toz uninstall` را در cmd اجرا کن. این دستور همه چیز، از جمله گفتگوها و تنظیمات، را حذف می‌کند.

یا اسکریپت حذف را مستقیم اجرا کن.

روی لینوکس یا macOS:

```bash
curl -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/uninstall.sh | bash
```

روی ویندوز (در cmd یا PowerShell):

```powershell
curl.exe -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/uninstall.ps1 | powershell -NoProfile -ExecutionPolicy Bypass -Command -
```

در PowerShell می‌توانی به‌جای آن از این هم استفاده کنی:

```powershell
irm https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/uninstall.ps1 | iex
```

این دستور میان‌برها، دستور `toz` و پوشهٔ `~/Toz-Agent` (در ویندوز `%USERPROFILE%\Toz-Agent`) را همراه با گفتگوها و تنظیمات حذف می‌کند. پیش از حذف تایید می‌گیرد. برای حذف بدون پرسش، در لینوکس یا مک از `| bash -s -- --yes` استفاده کن. در ویندوز هم می‌توانی از بخش برنامه‌های نصب‌شده حذفش کنی.

## اجرا

روی لینوکس یا مک:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

روی ویندوز (در PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python app.py
```

سپس `http://127.0.0.1:7171` را باز کن. روی ویندوز اگر پایتون با دستور `python` شناخته نشد، از `py` استفاده کن.

## تنظیم اتصال

نشانی سرور، کلید API، نام مدل و پوشهٔ کاری را از دکمهٔ «تنظیمات» وارد کن. با دکمهٔ «دریافت مدل‌ها» می‌توانی فهرست مدل‌های سرور را بگیری. سطح تلاش مدل را از دکمهٔ کنار کادر پیام بین low، medium، high، max و ultra انتخاب کن؛ این مقدار به صورت `reasoning_effort` به سرور فرستاده می‌شود. پوشهٔ کاری محلی است که ابزارها در آن کار می‌کنند؛ پیش‌فرض ریشهٔ پروژه است.

در تنظیمات می‌توانی چند پروفایل مدل بسازی (مثلاً اگنس و GLM، هر کدام با نشانی، کلید و مدل خودش). روی هر پروفایل کلیک کن تا فعال شود. با دکمه‌های مداد و سطل هر پروفایل را ویرایش یا حذف کن.

می‌توانی این مقدارها را با متغیر محیطی هم بدهی:

- `TOZ_BASE_URL`
- `TOZ_API_KEY`
- `TOZ_MODEL`
- `TOZ_WORKSPACE`
- `TOZ_SECRET_KEY`

## ابزارها

- `run_command`: اجرای فرمان شل در پوشهٔ کاری با مهلت زمانی. روی لینوکس bash و روی ویندوز PowerShell (یا cmd) استفاده می‌شود.
- `read_file`: خواندن فایل با شمارهٔ خط.
- `write_file`: ساخت یا بازنویسی فایل.
- `edit_file`: جایگزینی دقیق یک بخش از فایل.
- `list_directory`: فهرست فایل‌ها و پوشه‌ها.
- `search_files`: جستجوی عبارت باقاعده در فایل‌ها.
- `fetch_url`: دریافت متن یک نشانی وب.
- `generate_image`: ساخت تصویر از دستور متنی.
- `edit_image`: ویرایش تصویر موجود (تغییر پس‌زمینه، حذف یا اضافه کردن شیء، تغییر سبک). تصویر می‌تواند فایلی در پوشهٔ کاری یا تصویری باشد که در چت فرستاده‌ای.
- `generate_speech`: ساخت پیام صوتی از متن. اگر سرور مدل صدا نداشته باشد، از موتور صدای محلی سیستم استفاده می‌شود: روی لینوکس espeak-ng، espeak یا pico2wave؛ روی ویندوز صداگذاری داخلی PowerShell؛ روی مک فرمان `say`.
- `browser`: باز کردن صفحه در مرورگر بی‌سر (Chromium) و خواندن متن یا گرفتن اسکرین‌شات. به Node.js، بستهٔ `playwright` و یک مرورگر Chromium، Chrome یا Edge نیاز دارد. اگر Playwright مرورگر خودش را نصب کرده باشد، همان استفاده می‌شود.
- `generate_video`: ساخت ویدیوی کوتاه از دستور متنی.
- `create_document`: ساخت فایل Word (`.docx`)، پاورپوینت (`.pptx`) یا PDF از متن Markdown، با پشتیبانی از راست‌به‌چپ فارسی.
- `read_document`: خواندن متن فایل Word، پاورپوینت یا PDF همراه با شمارهٔ بند، اسلاید و صفحه و اندازهٔ صفحه.
- `edit_document`: ویرایش فایل‌ها: جایگزینی متن، افزودن متن، ویرایش یا حذف بند، افزودن یا حذف اسلاید، نوشتن متن روی صفحهٔ PDF، چرخش، حذف، ادغام و جدا کردن صفحه‌های PDF.

ساخت صدا روی هر سه سیستم بدون نصب اضافه کار می‌کند. ابزار مرورگر روی هر سه سیستم کار می‌کند، به شرطی که Node.js و playwright نصب باشند: `npm install -g playwright` و در صورت نیاز `npx playwright install chromium`. روی ویندوز Chrome یا Edge و روی مک Chrome، Chromium یا Edge هم پذیرفته می‌شوند.

تصویر، صوت و ویدیوی ساخته‌شده در همان چت برای تو نمایش داده می‌شود.

ابزارها فقط داخل پوشهٔ کاری کار می‌کنند و مسیر بیرون آن را رد می‌کنند.

## ساختار

- `app.py`: نقطهٔ ورود برنامه، رویدادهای Socket.IO و منطق گفتگو.
- `config.py`: تنظیمات برنامه.
- `extensions.py`: افزونه‌های Flask مثل دیتابیس.
- `models/`: مدل‌های دیتابیس.
- `services/`: سرویس‌های ایجنت، مدل زبانی، ابزارها، فرمان‌ها و ترجمه.
- `blueprints/`: بلوپرینت‌های Flask برای مسیرها.
- `scripts/`: اسکریپت‌های نصب، اجرا و لانچر.
- `templates/` و `static/`: صفحهٔ گفتگو، CSS و جاوااسکریپت.
