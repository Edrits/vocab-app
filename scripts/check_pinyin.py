#!/usr/bin/env python3
"""Compare pinyin with hanzi, character by character. Used by add_words.py.

    python3 scripts/check_pinyin.py [<entries.json>]     # defaults to vocab.json

Needs pypinyin (`pip install pypinyin`). Returns two kinds of finding:
    error — a syllable is missing, extra, or not a reading that character has
    query — a possible reading, but not the usual one in this phrase (佣金 is
            yòngjīn, though 佣 can be yōng). Often fine; look it up before moving on.
Text containing digits can't be lined up reliably, so its errors become queries.
"""
import json
import re
import sys
import unicodedata as ud
from pathlib import Path

try:
    from pypinyin import Style, lazy_pinyin, pinyin
except ImportError:
    pinyin = None

NOT_PINYIN = re.compile(r"[^a-zāáǎàēéěèīíǐìōóǒòūúǔùüǖǘǚǜńňǹḿ]")
EXTRA = {"一": {"yí", "yì"}, "不": {"bú"}, "儿": {"r"}, "谁": {"shéi", "shuí"}, "亖": {"sǐ"}, "哕": {"yuě"}, "嬷": {"mó"}}


def clean(s):
    return NOT_PINYIN.sub("", ud.normalize("NFC", s.lower()))


def toneless(s):
    return "".join(c for c in ud.normalize("NFD", s) if c not in "\u0300\u0301\u0304\u030c")


def is_hanzi(c):
    return "\u3400" <= c <= "\u9fff"


def compare(text, reading):
    """Return (errors, queries) for one hanzi string and its pinyin."""
    s = clean(reading)
    paths = {0: []}  # position in s -> readings chosen so far
    for i, c in enumerate(text):
        if is_hanzi(c):
            opts = {clean(p) for p in pinyin(c, heteronym=True, style=Style.TONE)[0]} | EXTRA.get(c, set())
            opts |= {toneless(o) for o in opts}  # neutral tone is always allowed
        elif c.isascii() and c.isalpha():
            opts = {c.lower()}
        else:
            continue
        nxt = {}
        for at, chosen in paths.items():
            for o in opts:
                if o and s.startswith(o, at):
                    nxt.setdefault(at + len(o), chosen + [(i, o)])
        if not nxt:
            at = max(paths)
            return [f"at “{text[max(0, i-3):i+4]}”: {c} doesn't match pinyin “{s[at:at+8] or '(ends)'}”"], []
        paths = nxt
    if len(s) not in paths:
        return [f"pinyin has extra text at the end: “{s[max(paths):]}”"], []
    usual = lazy_pinyin(text, style=Style.TONE, errors=lambda x: list(x))
    queries = []
    if len(usual) == len(text):
        for i, got in paths[len(s)]:
            c, want = text[i], clean(usual[i])
            if is_hanzi(c) and c not in EXTRA and got != want and got != toneless(got) and want != toneless(want):
                queries.append(f"“{text[max(0, i-2):i+3]}”: {c} is written {got}, usually {want} here")
    return [], queries


def check_entry(e):
    """Return (errors, queries) for one vocab entry, or None if pypinyin is missing."""
    if pinyin is None:
        return None
    errors, queries = [], []
    for h, p in (("hanzi", "pinyin"), ("example", "example_pinyin")):
        # Codes such as yyds or 630 are spelt out in full, so there is nothing to line up.
        if h == "hanzi" and re.search(r"[A-Za-z0-9/]", e[h]):
            continue
        errs, qs = compare(e[h], e[p])
        spelt = re.search(r"\d", e[h]) or any(t in e[h] for t in re.findall(r"[a-z]{3,}", e["hanzi"]))
        (queries if spelt else errors).extend(f"{p} {x}" for x in errs)
        queries.extend(f"{p} {x}" for x in qs)
    return errors, queries


if __name__ == "__main__":
    if pinyin is None:
        sys.exit("pypinyin is not installed: pip install pypinyin")
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "vocab.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    bad = 0
    for e in data if isinstance(data, list) else [data]:
        errs, qs = check_entry(e)
        bad += bool(errs)
        for kind, xs in (("ERROR", errs), ("query", qs)):
            for x in xs:
                print(f"{kind} {e['hanzi']}: {x}")
    sys.exit(1 if bad else 0)
