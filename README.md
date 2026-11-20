# b-ooksImages

مكتبة صور طبية كبيرة: كل صورة معها **الكابشن** و**المصدر** (الكتاب، الطبعة، رقم الشكل، رقم الصفحة، ملف Google Drive).
الذكاء الاصطناعي يبحث فيها ويجد الصورة المناسبة من بين آلاف الصور.

A large library of textbook figures. Every image has its caption and its source.
AI agents: read [`CLAUDE.md`](CLAUDE.md) first.

## البحث عن صورة / Find an image

```bash
pip install -r requirements.txt
python3 tools/search.py aortic valve
```

## إضافة صور / Add images

قل للذكاء: **«اذهب أضف صور إلى الكتاب»** (أو «أضف صور من كتاب كذا»).
سيقرأ `progress/` ليعرف أين توقّف العميل السابق، ويكمل من نفس الصفحة، ويستخرج **كل** الأشكال من المصدر،
ثم يتحقق أن لا شيء ناقص (`tools/audit.py`)، ثم يفتح PR يُدمج تلقائياً بعد نجاح الفحص.

```bash
python3 tools/status.py        # أين وصلنا؟ وما الخطوة التالية
```

## Layout

| Path | What |
|---|---|
| `sources/sources.json` | every source file in the Google Drive folder |
| `images/<book>/` | the images (JPEG) |
| `catalog/<book>.jsonl` | one record per image: caption, source, tags |
| `progress/<book>.json` | where extraction stopped — the hand-off between sessions |
| `tools/` | `status`, `fetch_source`, `extract`, `audit`, `review`, `search`, `validate` |
