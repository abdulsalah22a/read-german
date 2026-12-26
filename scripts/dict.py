#!/usr/bin/env python3
"""Build assets/dict.json: Arabic meaning + grammar for every word in the texts.

Two free sources, both fetched once and cached:
  * Arabic meanings: the @langle/de-ar data (German Wiktionary translation tables
    via kaikki.org + AI-written senses), CC BY-SA 4.0.
  * Grammar (verb: Präteritum / Partizip II / Hilfsverb, noun: Genus / Plural):
    de.wiktionary.org page source via the public MediaWiki API, CC BY-SA.

Usage:
    python3 scripts/dict.py --fetch     # fetch missing pages into the cache
    python3 scripts/dict.py --build     # write assets/dict.json
    python3 scripts/dict.py             # both
"""
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from build import ROOT, load_days, words_in, audio_key

CACHE = pathlib.Path("/workspace/data/wiktionary-cache.json")
LANGLE_DIR = pathlib.Path("/workspace/data/langle-de-ar")
OUT = ROOT / "assets" / "dict.json"
API = "https://de.wiktionary.org/w/api.php"
UA = "read-german-dict/1.0 (personal reading site; contact: user)"
BATCH = 25


# ---------- corpus ----------

def corpus_words():
    """Every word form used in the texts or vocabulary lists (display form)."""
    words = {}
    for day in load_days():
        for t in day["texts"]:
            for p in t["paragraphs"]:
                for w in words_in(p):
                    words.setdefault(audio_key(w), w)
            for w, _ in t["woerter"]:
                words.setdefault(audio_key(w), w)
    return words


# ---------- arabic meanings ----------

def load_langle():
    data = {}
    if not LANGLE_DIR.exists():
        return data
    for f in sorted(LANGLE_DIR.glob("dict-*.json")):
        with open(f, encoding="utf-8") as fh:
            for word, payload in json.load(fh).items():
                senses = payload[0] if isinstance(payload, list) and payload else []
                out = []
                for sense in senses:
                    if isinstance(sense, list) and len(sense) >= 2:
                        out.append((sense[0], sense[1]))
                if out:
                    data[word.lower()] = out
    return data


ARTICLES = ("der ", "die ", "das ", "den ", "dem ")

# the handful of function words a gloss needs; the dictionary itself has no entry for them
FUNCTION_WORDS = {
    "der": "الـ (أداة تعريف)", "die": "الـ (أداة تعريف)", "das": "الـ (أداة تعريف)",
    "den": "الـ (نصب)", "dem": "للـ (جر)", "des": "الـ (إضافة)", "ein": "واحد / أداة تنكير",
    "eine": "أداة تنكير", "einen": "أداة تنكير (نصب)", "einem": "لـ (تنكير)",
    "er": "هو", "sie": "هي / هم", "es": "هو (محايد)", "ihn": "إياه", "ihm": "له",
    "ihnen": "لهم", "ihre": "لها / خاصتها", "ihren": "خاصتها (نصب)", "ihr": "لها / أنتم",
    "ich": "أنا", "du": "أنت", "wir": "نحن", "mich": "إياي", "mir": "لي", "dir": "لك",
    "sich": "نفسه", "man": "المرء", "und": "و", "aber": "لكن", "oder": "أو",
    "wenn": "إذا / عندما", "als": "عندما / كأن", "dass": "أن", "weil": "لأن",
    "noch": "ما زال / أيضًا", "schon": "بالفعل", "nur": "فقط", "auch": "أيضًا",
    "nicht": "ليس", "kein": "لا (نفي)", "keine": "لا (نفي)", "mit": "مع",
    "ohne": "بدون", "für": "لأجل", "von": "من", "zu": "إلى", "in": "في",
    "im": "في الـ", "am": "على الـ", "an": "على / إلى", "auf": "على", "aus": "من",
    "bei": "عند", "nach": "بعد / إلى", "vor": "قبل / أمام", "über": "فوق / عن",
    "unter": "تحت", "zwischen": "بين", "durch": "عبر", "gegen": "ضد", "um": "حول",
    "bis": "حتى", "seit": "منذ", "wieder": "مرة أخرى", "immer": "دائمًا",
    "sehr": "جدًا", "so": "هكذا", "wie": "كيف / مثل", "was": "ماذا", "wer": "من",
    "wo": "أين", "hier": "هنا", "dort": "هناك", "dann": "ثم", "jetzt": "الآن",
    "heute": "اليوم", "morgen": "غدًا / صباحًا", "gestern": "أمس", "einmal": "مرة",
    "etwas": "شيء ما", "nichts": "لا شيء", "jemand": "شخص ما", "niemand": "لا أحد",
    "alle": "كل", "alles": "كل شيء", "viel": "كثير", "wenig": "قليل",
    "mehr": "أكثر", "meist": "غالبًا", "schon wieder": "مرة أخرى",
}


def variants(word):
    """Lookup forms to try, most specific first."""
    out = [word]
    low = word.lower()
    for a in ARTICLES:
        if low.startswith(a):
            out.append(word[len(a):])
    if " " in word:
        parts = word.split()
        out.append(parts[-1])
        out.append(" ".join(parts[1:]))
    return out


def arabic_for(word, lemma, langle):
    for cand in variants(word) + [lemma or ""]:
        key = cand.lower()
        if key in langle:
            pos, meaning = langle[key][0]
            return meaning, pos
        if key in FUNCTION_WORDS:
            return FUNCTION_WORDS[key], None
    return None, None


# ---------- wiktionary ----------

def fetch(titles):
    """Fetch page source for up to BATCH titles in one API call."""
    params = {
        "action": "query", "format": "json", "formatversion": "2",
        "prop": "revisions", "rvprop": "content", "rvslots": "main",
        "titles": "|".join(titles), "redirects": "1",
    }
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.loads(r.read())
            break
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (429, 503):
                time.sleep(20 * (attempt + 1))
                continue
            raise
    else:
        raise last
    out = {}
    for p in data.get("query", {}).get("pages", []):
        title = p.get("title")
        revs = p.get("revisions") or []
        if not revs:
            out[title] = ""
            continue
        out[title] = revs[0].get("slots", {}).get("main", {}).get("content", "")
    return out


def param(block, name):
    m = re.search(r"\|\s*" + re.escape(name) + r"\s*=\s*([^\n|}]*)", block)
    return m.group(1).strip() if m else None


def template(text, name):
    i = text.find("{{" + name)
    if i < 0:
        return None
    depth, j = 0, i
    while j < len(text):
        if text.startswith("{{", j):
            depth += 1
            j += 2
            continue
        if text.startswith("}}", j):
            depth -= 1
            j += 2
            if depth == 0:
                return text[i:j]
            continue
        j += 1
    return text[i:]


def german_section(text):
    """The German part of a page (a page can hold several languages)."""
    m = re.search(r"^==\s*[^=\n]*\(\{\{Sprache\|Deutsch\}\}\)\s*==\s*$", text, re.M)
    if m:
        rest = text[m.end():]
        nxt = re.search(r"^==\s*[^=\n]*\(\{\{Sprache\|", rest, re.M)
        return rest[:nxt.start()] if nxt else rest
    return text


def parse_page(text):
    """Grammar + lemma for one wiktionary page."""
    info = {}
    if not text:
        return info
    sec = german_section(text)
    pos = None
    for p in ("Verb", "Substantiv", "Adjektiv", "Adverb", "Konjugierte Form", "Deklinierte Form"):
        if re.search(r"\{\{Wortart\|" + p + r"\|Deutsch", sec):
            pos = p
            break
    info["pos"] = pos

    patterns = [
        r"\{\{Grundform\|([^}|]+)",
        r"\{\{Grundformverweis Konj\|([^}|]+)",
        r"\{\{Grundformverweis Dekl\|([^}|]+)",
        r"\{\{Grundformverweis\|([^}|]+)",
        r"des (?:Verbs|Substantivs|Adjektivs|Adverbs) \[\[([^\]|#]+)",
    ]
    for rx in patterns:
        m = re.search(rx, sec)
        if m:
            info["lemma"] = m.group(1).strip().replace("'", "")
            break

    vt = template(sec, "Deutsch Verb Übersicht")
    if vt:
        info["praet"] = param(vt, "Präteritum_ich")
        info["part2"] = param(vt, "Partizip II")
        aux = param(vt, "Hilfsverb")
        aux2 = param(vt, "Hilfsverb*")
        info["aux"] = aux or aux2
        if aux and aux2:
            info["aux_alt"] = aux2

    if not info.get("praet"):
        m = re.search(r"\{\{Prät\.\}\}\s*([^\n,]+)", sec)
        if m:
            info["praet"] = m.group(1).strip()
    if not info.get("part2"):
        m = re.search(r"\{\{Part\.\}\}\s*([^\n,]+)", sec)
        if m:
            info["part2"] = m.group(1).strip()

    st = template(sec, "Deutsch Substantiv Übersicht")
    if st:
        g = param(st, "Genus")
        info["genus"] = {"m": "der", "f": "die", "n": "das"}.get((g or "").lower(), g)
        pl = param(st, "Nominativ Plural")
        if pl:
            info["plural"] = pl
    if not info.get("genus"):
        m = re.search(r"\{\{Deutsch Substantiv[^}]*\|Genus=([mfn])", sec)
        if m:
            info["genus"] = {"m": "der", "f": "die", "n": "das"}[m.group(1)]
    return info


def load_cache():
    return json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}


def save_cache(cache):
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")


def fetch_missing(words):
    cache = load_cache()
    forms = sorted(set(words.values()))
    need = [w for w in forms if w not in cache]
    # second round: lemmas discovered in the first round
    rounds = 0
    while need and rounds < 3:
        rounds += 1
        print("fetching %d titles (round %d)" % (len(need), rounds))
        for i in range(0, len(need), BATCH):
            chunk = need[i:i + BATCH]
            try:
                pages = fetch(chunk)
            except Exception as exc:
                print("  request failed:", exc)
                time.sleep(2)
                continue
            for title, text in pages.items():
                cache[title] = parse_page(text)
            for t in chunk:
                cache.setdefault(t, {})
            save_cache(cache)
            time.sleep(1.2)
        need = [w for w in forms if w not in cache]
        lemmas = sorted({c.get("lemma") for w, c in cache.items()
                         if w in forms and c.get("lemma") and c["lemma"] not in cache})
        need = sorted(set(need) | set(lemmas))
        if not need:
            break
    return cache


def content_meanings():
    """Hand-written vocabulary pairs from the texts win over the dictionary."""
    out = {}
    for day in load_days():
        for t in day["texts"]:
            for w, m in t["woerter"]:
                out[w] = m
    return out


def build(words, cache, langle):
    entries = {}
    hand = content_meanings()
    for key, form in sorted(words.items()):
        info = cache.get(form, {})
        if not info:
            for cand in variants(form):
                if cache.get(cand):
                    info = cache.get(cand)
                    break
        lemma = info.get("lemma") or form
        linfo = cache.get(lemma, {})
        ar, pos_ar = arabic_for(form, lemma, langle)
        if form in hand:
            ar = hand[form]
        e = {"l": lemma}
        if ar:
            e["ar"] = ar
        pos = linfo.get("pos") or info.get("pos")
        if pos == "Verb":
            e["pos"] = "v"
            for k, out in (("praet", "p"), ("part2", "pp"), ("aux", "aux")):
                v = linfo.get(k) or info.get(k)
                if v:
                    e[out] = v
        elif pos == "Substantiv":
            e["pos"] = "n"
            g = linfo.get("genus") or info.get("genus")
            pl = linfo.get("plural") or info.get("plural")
            if g:
                e["g"] = g
            if pl:
                e["pl"] = pl
        elif pos in ("Adjektiv", "Adverb"):
            e["pos"] = "a"
        entries[form] = e
    doc = {
        "_meta": {
            "meanings": "@langle/de-ar (German Wiktionary translations via kaikki.org + AI senses), CC BY-SA 4.0",
            "grammar": "de.wiktionary.org, CC BY-SA 3.0",
            "note": "l = lemma, ar = Arabic meaning, pos = v/n/a, p = Präteritum, pp = Partizip II, aux = Hilfsverb, g = Genus, pl = Plural",
        },
        "w": entries,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    filled = sum(1 for e in entries.values() if e.get("ar"))
    print("dict: %d words, %d with Arabic meaning, %.0f KB"
          % (len(entries), filled, OUT.stat().st_size / 1024))


def main():
    words = corpus_words()
    langle = load_langle()
    cache = load_cache()
    if "--build" not in sys.argv:
        cache = fetch_missing(words)
    build(words, cache, langle)


if __name__ == "__main__":
    main()
