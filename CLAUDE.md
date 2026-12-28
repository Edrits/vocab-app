# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A personal, single-user web app for learning trending Chinese *netizen* vocabulary (internet slang, memes, social trends, the odd chengyu) with spaced-repetition flashcards. No build step, no framework — plain static files, plus one tiny Cloudflare Worker for progress sync.

## Running it

```
./start.command          # opens the app in the browser + serves on :4173
# or:
python3 -m http.server 4173   # then visit http://localhost:4173
```

The app **must** be served over HTTP, not opened as a `file://` — it `fetch`es `vocab.json`, which browsers block on the file protocol.

There are no tests, linter, or build. Verify changes by loading the page and exercising the tabs.

## Deployment

Live at **https://edrits.github.io/vocab-app/** via GitHub Pages, serving the `main` branch of `github.com/Edrits/vocab-app` (root folder). Deploying = pushing to `main`; Pages picks it up within a couple of minutes. Edward uses it from his phone as a home-screen web app, so after a vocab fetch or app change, commit and push to make it reach him.

## Architecture

Eight moving parts:

- **`vocab.json`** — the entire database: a flat array of word entries. Each entry's schema and the quality bar are documented in `DAILY_FETCH.md`. **Don't read it wholesale or hand-edit it — it grows daily.** To see what's in the deck, extract keys via a shell one-liner (see `DAILY_FETCH.md`); to add words, write the new entries to a scratch file and run `python3 scripts/add_words.py <file>`, which validates, dedupes on `id`/`hanzi`, appends, and prints deck stats. It also compares pinyin with the hanzi (`scripts/check_pinyin.py`, needs `pypinyin`); `--check` validates without writing.
  - **Sourcing is mandatory.** Every entry carries a `sources` field — a JSON array of one or more objects `{ "url", "note", "lang" }` — that backs up the term and its example. `url` is an http(s) link to the evidence; `note` is a short human citation (source name + what it is), in **Mandarin or English**; `lang` is `"zh"` or `"en"`. Multiple sources are fine (list them all). Sourcing is **not** rendered on the study card — it exists to make each entry verifiable and to be extracted on export. `add_words.py` (and `scripts/backfill_sources.py`, which patches `sources` onto existing entries in place) reject any malformed `sources`. (Note: entries added before this rule are being backfilled — see the plan memory.)
  - **`short` is mandatory.** A plain-English gloss of 60 characters or fewer with no hanzi. It leads the study card, Browse rows and quiz options via `gloss()`; `meaning` holds the nuance.
  - **`printed` (optional).** A `YYYY-MM-DD` date on entries that have gone out on a printed glossary. It is set after a print run, never by the daily fetch, and `add_words.py` only checks its format. In the app it drives the **Hide printed** toggle in Browse, which also applies to exports, and it is an export column.
- **`reference.json`** — read-only reference material, deliberately **separate from `vocab.json`**: two collections (`ran`, `utterances`), each with a `title`, `subtitle`, ordered `groups`, and `items` (`hanzi`, `pinyin`, `gloss`, `group`, `note`, `example`, `example_pinyin`, `example_translation`, plus an optional `blend` note on how a phrase slurs together in fast speech, rendered as a "Said fast" row). Loaded lazily the first time a reference mode is opened. These entries never enter the review queue and never touch SRS state; the daily netizen fetch does not own this file. **Add to it with `python3 scripts/add_utterances.py <file> [collection]`** (validates the schema, checks each `group` exists, dedupes on `hanzi`; `collection` defaults to `utterances`, pass `ran` for the 然-combos set) rather than hand-editing. New entries carry a `sources` array of `{url, note, lang}` usage evidence (the 51 original hand-added entries predate this and have none); `sources` is never rendered in the app.
- **`index.html`** — the whole app (markup, CSS, and vanilla JS inline). Four tabs: **Study** (SM-2-lite flashcards), **Quiz** (multiple-choice rounds on words already met, XP only — never touches the SRS schedule), **Browse** (search/sort/filter list), and **Me** (netizen rank + XP, 打卡 streak heatmap, word of the day, mastery). Two further **reference modes** sit behind the **Guides** taskbar button — **然 combos** (`mode: ran`) and **口头禅 · Utterance glossary** (`mode: talk`), both read-only and fed from `reference.json`. `render()` dispatches to `renderStudy`/`renderQuiz`/`renderBrowse`/`renderMe` by the current `mode`, or to `renderReference()` when `REF_MODES` maps that mode to a collection. Pinyin renders tone-coloured via `tonePinyin()`; audio uses the browser's built-in zh-CN speech synthesis. Category styling keys off `cat-<category>` classes (e.g. chengyu renders gold).
  - **Look:** a 2000s net-café desktop. Panels are windows (`.panel > h3` draws the title bar), the nav is the taskbar, and a study card is a chat-room message. `deskSVG()` draws the dashboard desk, which gains one of `DESK_ITEMS` per rank and shows the newest four. All art is inline SVG; no external assets. Keep it calm: flat surfaces and one yellow button per screen.
  - **Readability (dyslexia-friendly):** Verdana for English, 16px+ reading text at 1.5+ line height, off-white cards, left-aligned text, no italics or block capitals, long passages split by `paras()`, and a read-aloud button on full meanings. Tone colours appear only on the headword, not in example sentences.
  - **First visit** (`renderWelcome()`): no PIN needed. Asks level and topics, stored in `meta.prefs`, which only reorder new cards. Editable from Me.
  - **Undo** (`undoGrade()`): one step, restoring the card, `meta` and session from a snapshot taken in `doGrade()`.
  - **The drop** (`dropPanel()`/`renderDrop()`): the Study dashboard leads with the words added since Edward last looked (14-day window, six per sitting), one card each with everything visible: meaning, example, full meaning, then `context`. Reading marks a word in `meta.drop.read` (inside the synced meta blob; `normaliseMeta()` fills the key in for older blobs), logs the day's 打卡 and gives a little XP, but never creates SRS state: the word stays a new card. `buildQueue()` puts up to three recent new cards ahead of due reviews so a short session still meets them.
  - **SRS grading** (`grade()`/`nextStep()`) has non-obvious tuning: ease floors at `MIN_EASE` (1.3), a forgotten card keeps half its interval via `LAPSE_KEEP` rather than resetting to zero, and a lapsed-then-relearning card resumes the interval it had at the lapse. `repairState()` is a one-off migration that bumps up cards left at a punishingly low ease by an older, harsher scheduler — read it before touching the grading formula, since a past version of this logic caused reviewed words to resurface too soon.
- **`watchlist.json`** — terms a daily fetch skipped but wants to revisit (too new, unverified, niche, or established-but-missing backfill), each with first/last-seen dates and a sighting count. Edward asks Claude directly to add words he meets in the wild; the app's "Spotted a word?" box was removed for security, so don't bring it back. The Worker's `/inbox` endpoint and `scripts/inbox.py` still exist but nothing in the app feeds them. Managed only via `python3 scripts/watch.py list|add|drop` (`list` flags terms due for a decision after 28 days, stale after 42 days unseen, and auto-removes any that reached the deck). Rules are in `DAILY_FETCH.md`. Never rendered in the app.
- **`retired.json`** — words cut from the deck on purpose (`{hanzi, retired, why}`). `add_words.py` and `watch.py` refuse them so the daily fetch can't bring them back. To cut a word, remove its entry from `vocab.json` and add it here; to restore one, take it off this list and recover the entry from git history.
- **`DAILY_FETCH.md`** — the recipe an agent follows to research trending terms and append them to `vocab.json`. A cloud routine ("Daily netizen vocab fetch", `trig_01APEPDtx3RGRXmK7r6kzzeg`, 05:30 UTC daily on Opus, manage at claude.ai/code/routines) executes it automatically in a fresh checkout and pushes straight to `main` — the old local scheduled task `daily-netizen-vocab-fetch` is paused but kept as a manual fallback; "grab today's words" runs it on demand. Keep roughly one chengyu per ~10 words, and commit + push afterwards so the live site updates.
- **`UTTERANCE_FETCH.md`** — the recipe for growing the `utterances` collection in `reference.json`: how to research spoken-discourse expressions that sit *outside* dictionary Mandarin (fillers, tags, reactions, closers), where to find real unscripted usage, and how to source and append them via `add_utterances.py`. Run on demand, not scheduled. Durable spoken habits go here; trending slang stays in `vocab.json`.
- **`sync-worker/worker.js`** — a Cloudflare Worker (deployed at `vocab-sync.neddritchie.workers.dev`, KV namespace bound as `SYNC`) that stores one progress blob per PIN (keyed by SHA-256 of the `X-Pin` header), plus a per-PIN "words I saw" inbox at `/inbox` (GET/POST/DELETE). The client half lives in `index.html` (`SYNC_URL` constant): pull on open/foreground, debounced push after every save, last-write-wins on `meta.lastSaved`. **The repo copy of worker.js is the source of truth, but deploys are manual** — Edward pastes it into the Cloudflare dashboard (no wrangler/Node on this Mac), so flag loudly if you change it.

Key design point: **review progress lives in the browser's `localStorage`** (SRS state under `netizen-vocab-srs-v1`; XP/streak/activity under `netizen-vocab-meta-v1`; sync PIN under `netizen-vocab-sync-pin`), never in `vocab.json`. Cloud sync mirrors those blobs to the Worker but the same rule holds: don't write SRS state into `vocab.json`.

## Conventions

- Use **UK spelling** in any user-facing copy and comments (e.g. *colour*, *practise*, *behaviour*).
- Pinyin uses tone marks (ā á ǎ à), not tone numbers.
