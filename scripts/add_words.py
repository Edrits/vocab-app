#!/usr/bin/env python3
"""Append new vocab entries to vocab.json — validates, dedupes, then writes.

Usage:
    python3 scripts/add_words.py [--check] <new-entries.json> [<db.json>]

--check validates and reports without writing anything.

<new-entries.json> is a JSON array (or single object) of candidate entries in
the schema documented in DAILY_FETCH.md. <db.json> defaults to vocab.json in
the repo root.

Agents: never hand-edit vocab.json or read it wholesale — draft your new
entries in a scratch file and run this. Duplicates are skipped with a warning;
schema errors abort with no changes written.
"""
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_pinyin  # noqa: E402
import watch  # noqa: E402

# String fields — every one required and non-empty. `sources` is handled
# separately below because it is an array, not a string.
REQUIRED = [
    "id", "hanzi", "pinyin", "literal", "short", "meaning", "meaning_zh",
    "example", "example_pinyin", "example_translation", "context",
    "category", "date_added",
]
SHORT_MAX = 60  # characters; it has to fit a quiz button on a phone
CONTEXT_MAX = 900  # characters; the whole story shows on the card, so keep it readable
# Pages whose content changes by the hour: fine as a trend sighting, useless as proof.
LIVE_BOARD = re.compile(r"top\.baidu\.com/board|s\.weibo\.com/top|douyin\.com/hot")
CATEGORIES = {"slang", "social", "meme", "abbreviation", "news", "chengyu"}
SOURCE_LANGS = {"zh", "en"}


# Text in the deck is rendered as HTML in the app, and it is written by an agent
# that reads the open web — so refuse anything that could open a tag. A bare
# comparison like "佛系 < 躺平" is fine; "<script", "</", "<!--" are not.
MARKUP = re.compile(r"<[a-zA-Z/!?]")


def markup_errors(value, label):
    """Walk strings, lists and dicts; report every string that looks like markup."""
    if isinstance(value, str):
        return [f"{label}: contains HTML-like markup ('<' followed by a tag) — rephrase"] if MARKUP.search(value) else []
    if isinstance(value, list):
        return [e for j, v in enumerate(value, 1) for e in markup_errors(v, f"{label}[{j}]")]
    if isinstance(value, dict):
        return [e for k, v in value.items() for e in markup_errors(v, f"{label}.{k}")]
    return []


def fail(msg):
    print(f"ERROR: {msg}")
    sys.exit(1)


def validate_sources(src, i):
    """`sources` is a non-empty array of {url, note, lang} objects.

    url  — an http(s) link to the evidence (required)
    note — a short human citation: source name + what it is (required)
    lang — "zh" or "en", the language of the source (required)

    Shared by add_words.py (new entries) and backfill_sources.py (existing).
    """
    if not isinstance(src, list) or not src:
        return [f"entry {i}: 'sources' must be a non-empty array of {{url, note, lang}} objects"]
    errs = []
    for j, s in enumerate(src, 1):
        if not isinstance(s, dict):
            errs.append(f"entry {i} source {j}: must be an object with url/note/lang")
            continue
        url, note, lang = s.get("url"), s.get("note"), s.get("lang")
        if not isinstance(url, str) or not re.match(r"https?://\S", url.strip()):
            errs.append(f"entry {i} source {j}: 'url' must be an http(s) link")
        if not isinstance(note, str) or not note.strip():
            errs.append(f"entry {i} source {j}: 'note' must be a non-empty string")
        if lang not in SOURCE_LANGS:
            errs.append(f"entry {i} source {j}: 'lang' must be 'zh' or 'en'")
    return errs


def norm(s):
    return unicodedata.normalize("NFC", s.strip().lower())


def validate(entry, i):
    errs = []
    for field in REQUIRED:
        v = entry.get(field)
        if not isinstance(v, str) or not v.strip():
            errs.append(f"entry {i}: missing or empty '{field}'")
    errs += validate_sources(entry.get("sources"), i)
    errs += markup_errors(entry, f"entry {i}")
    if errs:
        return errs
    if entry["category"] not in CATEGORIES:
        errs.append(f"entry {i} ({entry['hanzi']}): category '{entry['category']}' "
                    f"not one of {sorted(CATEGORIES)}")
    if len(entry["short"]) > SHORT_MAX:
        errs.append(f"entry {i} ({entry['hanzi']}): 'short' is {len(entry['short'])} characters, max {SHORT_MAX}")
    if re.search(r"[\u3400-\u9fff]", entry["short"]):
        errs.append(f"entry {i} ({entry['hanzi']}): 'short' must be plain English, no hanzi (it's a quiz prompt)")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry["date_added"]):
        errs.append(f"entry {i} ({entry['hanzi']}): date_added must be YYYY-MM-DD")
    # Optional: the date this word went out on a printed glossary. Set by hand
    # after a print run, never by the daily fetch.
    if "printed" in entry and not (isinstance(entry["printed"], str)
                                   and re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry["printed"])):
        errs.append(f"entry {i} ({entry['hanzi']}): printed must be YYYY-MM-DD when present")
    if len(entry["context"]) > CONTEXT_MAX:
        errs.append(f"entry {i} ({entry['hanzi']}): 'context' is {len(entry['context'])} characters, max {CONTEXT_MAX} — cut it")
    if len(re.findall(r"[\u3400-\u9fff]", entry["context"])) > len(entry["context"]) * 0.4:
        errs.append(f"entry {i} ({entry['hanzi']}): 'context' must be written in English")
    if any("[[" in entry[f] for f in REQUIRED):
        errs.append(f"entry {i} ({entry['hanzi']}): write a deck word's hanzi, not a [[slug]] — the app shows it raw")
    if all(LIVE_BOARD.search(s["url"]) for s in entry["sources"]):
        errs.append(f"entry {i} ({entry['hanzi']}): the only source is a live hot-search board — add one that will still say this tomorrow")
    for f in ("pinyin", "example_pinyin"):
        if re.search(r"[a-zA-Zü]\d", entry[f]):
            errs.append(f"entry {i} ({entry['hanzi']}): '{f}' looks like tone numbers — "
                        f"use tone marks (ā á ǎ à)")
    if not re.fullmatch(r"[a-z0-9-]+", entry["id"]):
        errs.append(f"entry {i} ({entry['hanzi']}): id must be kebab-case ascii")
    return errs


def main():
    args = [a for a in sys.argv[1:] if a != "--check"]
    dry_run = "--check" in sys.argv
    if not args:
        fail(__doc__.strip())
    new_path = Path(args[0])
    db_path = Path(args[1]) if len(args) > 1 else Path(__file__).parent.parent / "vocab.json"

    try:
        candidates = json.loads(new_path.read_text(encoding="utf-8"))
    except Exception as e:
        fail(f"cannot parse {new_path}: {e}")
    if isinstance(candidates, dict):
        candidates = [candidates]
    if not isinstance(candidates, list) or not candidates:
        fail(f"{new_path} must be a JSON array of entries (or one object)")

    try:
        db = json.loads(db_path.read_text(encoding="utf-8"))
    except Exception as e:
        fail(f"cannot parse {db_path}: {e}")

    errs = [e for i, c in enumerate(candidates, 1) for e in validate(c, i)]
    retired = watch.retired_hanzi()
    errs += [f"entry {i} ({c['hanzi']}): retired from the deck on purpose (retired.json) — leave it out"
             for i, c in enumerate(candidates, 1) if c.get("hanzi") in retired]
    queries = []
    if not errs:
        if check_pinyin.pinyin is None:
            print("WARNING: pinyin not checked — run `pip install pypinyin` and try again")
        else:
            for i, c in enumerate(candidates, 1):
                bad, ask = check_pinyin.check_entry(c)
                errs += [f"entry {i} ({c['hanzi']}): {x}" for x in bad]
                queries += [f"{c['hanzi']}: {x}" for x in ask]
        queries += [f"{c['hanzi']}: only one source — find a second if you can" for c in candidates if len(c["sources"]) == 1]
        queries += [f"{c['hanzi']}: 'short' is the same as {e['hanzi']}'s — reword it" for c in candidates for e in db
                    if e["hanzi"] != c["hanzi"] and norm(e.get("short", "")) == norm(c["short"])]
    if errs:
        print("\n".join(errs))
        fail("validation failed — nothing written")
    if queries:
        print("PLEASE CHECK (may be fine):\n  " + "\n  ".join(queries))
    if dry_run:
        print(f"check only: {len(candidates)} entr{'y' if len(candidates) == 1 else 'ies'} valid, nothing written")
        return

    ids = {norm(e["id"]) for e in db}
    hanzi = {norm(e["hanzi"]) for e in db}
    added, skipped = [], []
    for c in candidates:
        if norm(c["id"]) in ids or norm(c["hanzi"]) in hanzi:
            skipped.append(c["hanzi"])
            continue
        db.append(c)
        ids.add(norm(c["id"]))
        hanzi.add(norm(c["hanzi"]))
        added.append(c["hanzi"])

    if added:
        db_path.write_text(json.dumps(db, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")

    cats = Counter(e["category"] for e in db)
    chengyu = cats.get("chengyu", 0)
    ratio = f"1 per {len(db) // chengyu}" if chengyu else "none yet"
    print(f"added {len(added)}: {', '.join(added) or '—'}")
    if skipped:
        print(f"skipped duplicates: {', '.join(skipped)}")
    print(f"total {len(db)} | chengyu {chengyu} ({ratio}) | "
          + ", ".join(f"{k} {v}" for k, v in sorted(cats.items())))


if __name__ == "__main__":
    main()
