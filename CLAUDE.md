# b-ooksImages — instructions for AI agents

This repo is a large, searchable library of figures taken from medical textbooks.
Every image has a **caption** and a **source** (book, edition, figure number, PDF page,
Google Drive file). Sources live in a Google Drive folder and are listed in
`sources/sources.json`.

Two kinds of jobs come here. Identify which one you were given.

---

## Job A — "find me an image" (using the library)

```bash
python3 tools/search.py coarctation CT            # words in caption / tags / chapter
python3 tools/search.py "mitral valve" --book khonsari-safeguards
python3 tools/search.py 54.23                     # by figure number
python3 tools/search.py coarctation --tag ct --tag mri   # only CT/MRI (tags: ct mri echo angiography radiograph ultrasound pet fluoroscopy endoscopy histology photograph specimen operative-technique anatomy)
python3 tools/search.py aortic valve --json       # full records
python3 tools/eval_search.py                      # search quality on tests/golden_queries.json
```

Ranking is BM25 over caption, tags, the book's own text about the figure (`context`), and
chapter, with word normalisation and abbreviation/synonym expansion (`SYN` in
`tools/search.py`). If a real search fails to find a good image, add that query and the right
image id to `tests/golden_queries.json` (never delete one to raise the score), then improve
`SYN`/tags until `eval_search.py` passes. Backfill context for a book: `python3 tools/context.py <slug>`. Tags come from `python3 tools/autotag.py` (caption words only); the search index is cached in `~/.cache/b-ooks-index.pkl` and rebuilds itself when a catalog changes.

Each hit gives the image path (`images/<book>/<file>.jpg`), the caption and a ready-made
citation. Look at the image (Read tool) before using it. Always give the citation with it.
Catalog format: `catalog/<book>.jsonl`, one JSON object per line (see "Catalog record" below).

---

## Job B — "add images" / "اذهب أضف صور" (growing the library)

The user may say just "add images", or "add images from <book>". Either way you pick up
**exactly where the previous session stopped**. Follow these steps in order.

### 1. Find where the last session stopped

```bash
pip install -r requirements.txt   # PyMuPDF
python3 tools/status.py
```

`status.py` prints every book's state and a `NEXT:` line. Do what `NEXT:` says unless the user
named a specific book. States: `not_started` → `in_progress` (pages left) → `extracted`
(all pages done, review items left) → `done`.

Also re-list the Drive folder (`drive_folder_id` in `sources/sources.json`) with the Google
Drive search tool (`parentId = '<folder id>'`, page through every `nextPageToken`). **New files appear in the folder while you work** (the user keeps uploading), so re-list at the start of
every session and again before you finish. Rules for registering them:
- **One edition per book.** If the folder holds two editions/copies of the same book (compare titles and the
  PDF metadata with `tools/probe.py`), extract only the newest and record the other under
  `"skipped_editions"` in `sources/sources.json`. Never extract the same book twice.
- A multi-part book (`.part-aa`, `.part-ab`, ...) is complete only when the parts are contiguous from `aa`
  and the last part is smaller than 99614720 bytes. Otherwise list it under `"incomplete_uploads"` and
  recheck on the next session; do not extract it yet.
- Any file
not yet in `sources.json` is a new source: add it (group `.part-aa`, `.part-ab`, … of one book
into one entry, with each part's id and exact byte size). **No Drive file may be left out.**

### 2. Get the PDF

```bash
python3 tools/fetch_source.py <slug>      # downloads all parts, checks sizes, joins them
```

Parts are raw byte chunks of one PDF; a single part is not a readable PDF. The joined file is
cached in `~/.cache/b-ooks-sources/` and must never be committed. If the direct download
fails, use the Google Drive MCP `download_file_content` tool for each part instead and join
them in name order (`cat a b c > book.pdf`), then pass `--pdf` to the tools below.

### 2b. Set the book's scope (first session on a book only)

```bash
python3 tools/toc.py <slug> --level 1
```

Scope of the library: **cardiac, thoracic and vascular surgery, and the imaging
(CT, MRI, echo, angiography, X-ray) of those fields.** Exclude statistical tables and
charts and unimportant/decorative images. For broad books (Netter, Braunwald, Feigenbaum)
put regexes for out-of-scope chapters in `"exclude_chapters"` (or in-scope ones in
`"include_chapters"`) for that book in `sources/sources.json`. Caption rules in
`tools/scope.py` also skip tables, charts/algorithms and ECG tracings. Everything skipped
is logged in `progress/<slug>.json` `"excluded"` with its reason.

Books in scope: Doty, Khonsari, Cardiac Surgery in the Adult, Mavroudis, Sabiston & Spencer,
Shields, Pearson, Rutherford, Haimovici, Netter, Braunwald, Feigenbaum. (Kirklin is in Drive;
the user has not yet confirmed whether to include it — ask before starting it.)

### Keep going without stopping

The user wants continuous work until every book in `sources.json` is `done`. An hourly wake-up message
(scheduled task `b-ooksImages hourly continue`) re-enters the session if it was cut off by usage limits: when it
fires, run `tools/status.py` and continue at `NEXT:` exactly as above. Open one PR per finished book (or per
batch of small books) and subscribe to it; never leave finished work only on the branch.

### 3. Extract

```bash
python3 tools/extract.py <slug>                      # resumes at progress next_page, runs to the end
python3 tools/extract.py <slug> --pages-per-run 400  # or do a chunk (use for very large books)
```

A 600-page book takes ~20 s. **On a book you have not run before, first test ~40 pages
from the middle of the book (a scratch run: delete its outputs afterwards, so progress stays
contiguous from page 1), look at the images and captions, and fix the script if needed.**
Special books: **Doty** has its legend ("Figure 11-2 A ... B ...") on the page *before* the
drawings page, so it is extracted with `python3 tools/extract_doty.py doty-cardiac` (done).
**Scanned books** (every page one big image, no text; `tools/probe.py` shows `text=0/..`) use
`python3 tools/extract_scanned.py <slug>` (OCR with rapidocr; ~7 s per page; run it in the background).
**A book made of phone photographs of text pages** (e.g. Thoracic Surgery Secrets) has no figures: close it in
`progress/<slug>.json` with a note. Probe every new book first: `python3 tools/probe.py <slug>`.
**Books whose figures are video stills with legends like "Clip 3 <text>"** (Hraška's Surgical Management
of Congenital Heart Disease) set `"legend_style": "clip"` for the book in `sources/sources.json`; their labels
become `clip-N`.
**Netter's Atlas in Drive is the Spanish edition** (plates, no "Figure n.n" legends); the repo is
English only, so it has NOT been extracted; ask the user before touching it.
Mixed layouts are normal: if a book has many `needs_review` entries, find the layout cause
(`python3 tools/extract.py <slug> --redo-review` retries them with tighter grouping) before
cropping by hand.

### 4. Check nothing is missing

```bash
python3 tools/audit.py <slug>
```

Lists every figure number the book's text mentions that has no image (ignoring chapters
excluded by the book's scope), and where a legend-like line for it exists. Figure numbers still
listed stay in `audit_missing` in `progress/<slug>.json`, which keeps the book from being marked
`done`; many are cross-references to other books/chapters. For each one: find
it in the PDF and add it (re-run extract on that page with `--start/--end`, or fix with
`review.py`), or, if the text cites a figure that does not exist (e.g. a figure in another
book), add the number to `"audit_ok"` in `progress/<slug>.json`.

### 5. Review flagged images

```bash
python3 tools/review_sheet.py <slug>[,<slug2>,...] --count 8 --out /tmp/sheet.png     # then open the PNG with Read
```

The sheet shows each flagged page with numbered RED boxes on candidate pictures and BLUE boxes on
legends (`--prev` shows the page before: figure printed before its legend). Per image pick one:
- picture boxes: `python3 tools/review.py cropgroups <id> 2` or `... 1,3` (union); `--page N` takes them from another page
- grid pages where pictures merged: `python3 tools/review.py cropabove <id> [<id> ...]` (area above each legend, in its column)
- by page fractions: `python3 tools/review.py crop <id> 0.05 0.1 0.95 0.6 [--page N]`, then `set <id> --ok`
- running-text sentence mistaken for a legend, chart, algorithm, table, placeholder:
  `python3 tools/review.py drop <id> --reason "..."` (reason is logged)
- a figure the extractor missed: `python3 tools/review.py add <slug> <label> --page N --box x0 y0 x1 y1 --caption "..."`

Merged pictures can also sit under legends that are NOT flagged (an "auto" entry holding a neighbour's
picture); when you handle a grid page, re-crop its sibling legends too. Check the result visually.

Optional enrichment that makes search better (do it when time allows, a batch at a time):
`python3 tools/review.py set <id> --tags "echo,mitral regurgitation"`.
Never invent content: captions come from the book. The repo is English only.

Also check scope (see "Scope" below): `python3 tools/review.py excluded <slug>` lists what
was skipped; undo a wrong exclusion with `review.py include`.

### 6. Validate, commit, push, merge — then hand off

```bash
python3 tools/validate.py         # must print OK
python3 tools/status.py --fix
```

- Commit in batches of at most ~300 MB of images (one book per commit is typical); push
  after each commit so a lost session loses nothing.
- Commit message: `Add <N> images from <book> (pages a-b)`.
- Open a pull request (not a draft) to `main` and enable auto-merge; the
  `validate-and-merge` workflow validates the PR and merges it automatically. If GitHub says
  auto-merge is unavailable, merge it yourself once the check is green.
- `progress/*.json` **is** the hand-off: the next session reads it via `status.py`.
  Before you stop, make sure the merged `main` has your progress file updated. If you stop
  mid-book, `next_page` already says where to continue.
- At the end, tell the user: books/pages done this session, images added, review items
  left, and the `NEXT:` line from `status.py`.

Only one session should work on a given book at a time. If two sessions run in parallel,
give them different books.

---

## Catalog record

```json
{"id": "khonsari-safeguards:fig-3.3",
 "file": "images/khonsari-safeguards/fig-3.3.jpg",
 "kind": "figure",                     // or "uncaptioned"
 "figure": "3.3",
 "caption": "FIG. 3.3 Purse-string suture within the coronary sinus ...",   // from the book
 "tags": [],                           // optional search keywords
 "chapter": "Chapter 3 ...",
 "source": {"book": "...", "edition": "...", "slug": "...", "pdf_page": 61, "printed_page": null,
            "drive_folder_id": "...", "drive_files": ["..."], "drive_file_ids": ["..."],
            "citation": "Khonsari's Cardiac Surgery ..., Figure 3.3, PDF page 61"},
 "width": 636, "height": 527,
 "status": "auto"}                     // auto | needs_review | reviewed
```

## Rules

- Every image in `images/` has exactly one catalog record, and every record has a caption and
  a source. `tools/validate.py` enforces this and CI blocks merging otherwise.
- Never commit source PDFs or `.part-*` files.
- Never delete an image without `review.py drop --reason` (it is logged in progress).
- Don't hand-edit `catalog/*.jsonl` in bulk with ad-hoc scripts that bypass these tools
  unless you run `validate.py` after.
