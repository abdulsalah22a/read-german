#!/usr/bin/env python3
"""Build the static site (index + one page per text) from content/day-*.json.

Usage:
    python3 scripts/build.py
"""
import datetime
import glob
import hashlib
import html
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
TEXTS_DIR = ROOT / "t"
AUDIO = ROOT / "assets" / "audio"

WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
          "August", "September", "Oktober", "November", "Dezember"]

UMLAUTS = [("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"),
           ("é", "e"), ("è", "e"), ("à", "a"), ("â", "a"), ("ê", "e"),
           ("î", "i"), ("ô", "o"), ("û", "u"), ("ç", "c")]

WORD_RE = re.compile(r"([A-Za-zÄÖÜäöüßÉéÀàÂâÊêÎîÔôÛûÇç][A-Za-zÄÖÜäöüßÉéÀàÂâÊêÎîÔôÛûÇç'\-]*)")


def asset_version():
    h = hashlib.sha1()
    for name in ("app.js", "style.css"):
        h.update((ROOT / "assets" / name).read_bytes())
    return h.hexdigest()[:8]


def de_date(iso):
    d = datetime.date.fromisoformat(iso)
    return "%s, %d. %s %d" % (WEEKDAYS[d.weekday()], d.day, MONTHS[d.month - 1], d.year)


def slugify(s):
    s = s.lower()
    for a, b in UMLAUTS:
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


def audio_key(word):
    w = word.lower()
    for a, b in UMLAUTS:
        w = w.replace(a, b)
    w = re.sub(r"[^a-z0-9]+", "", w)
    return w or "x"


def words_in(text):
    return WORD_RE.findall(text)


def collect_words():
    """Every distinct word used in a text or in a vocabulary list: key -> display form."""
    out = {}
    for day in load_days():
        for t in day["texts"]:
            for p in t["paragraphs"]:
                for w in words_in(p):
                    out.setdefault(audio_key(w), w)
            for w, _ in t["woerter"]:
                phrase = w
                out.setdefault(audio_key(phrase), phrase)
    return out


def load_days():
    days = []
    for f in sorted(glob.glob(str(CONTENT / "day-*.json"))):
        with open(f, encoding="utf-8") as fh:
            day = json.load(fh)
        day["_file"] = pathlib.Path(f).name
        for i, t in enumerate(day["texts"]):
            t["slug"] = "%s-%02d-%s" % (day["date"], i + 1, slugify(t["title"]))
            body = " ".join(t["paragraphs"])
            t["word_count"] = len(words_in(body))
            t["minutes"] = max(1, round(t["word_count"] / 60))
            t["url"] = "t/%s.html" % t["slug"]
        days.append(day)
    days.sort(key=lambda d: d["date"])
    return days


def span(w, timings):
    """One tappable word. data-s / data-e are the word's offsets in the text's audio file."""
    key = audio_key(w)
    t = timings.get(key)
    extra = ' data-s="%d" data-e="%d"' % (t[0], t[1]) if t else ""
    return ('<span class="w" role="button" tabindex="0" data-a="%s" data-w="%s"%s>%s</span>'
            % (key, html.escape(w), extra, html.escape(w)))


def render_paragraph(p, timings):
    out = []
    pos = 0
    for m in WORD_RE.finditer(p):
        out.append(html.escape(p[pos:m.start()]))
        out.append(span(m.group(1), timings))
        pos = m.end()
    out.append(html.escape(p[pos:]))
    return "".join(out)


HEAD = """<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<meta name="theme-color" content="#f8f5ef" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#14130f" media="(prefers-color-scheme: dark)">
<link rel="stylesheet" href="{base}assets/style.css?v={ver}">
</head>
<body data-base="{base}" data-audio="{audio}">
<div class="wrap">
<header class="site">
  <a class="brand" href="{base}">Deutsch lesen</a>
  <span class="level">B2</span>
</header>
"""

FOOT = """<footer class="foot">
  <p>Texte zum Lesen und Hören &middot; B2</p>
</footer>
</div>
<div id="toast" class="toast" role="status" aria-live="polite"></div>
<script src="{base}assets/app.js?v={ver}"></script>
</body>
</html>
"""


def build_text_page(t, day, prev_t, next_t, timings):
    base = "../"
    paras = "\n".join('    <p>%s</p>' % render_paragraph(p, timings) for p in t["paragraphs"])
    vocab = "\n".join(
        '    <li><button class="w vw" type="button" data-a="%s" data-w="%s"%s>%s</button>'
        '<span class="ar" lang="ar" dir="rtl">%s</span></li>'
        % (audio_key(w), html.escape(w),
           (' data-s="%d" data-e="%d"' % tuple(timings[audio_key(w)])) if audio_key(w) in timings else "",
           html.escape(w), html.escape(m))
        for w, m in t["woerter"]
    )
    pager = []
    if prev_t:
        pager.append('<a class="pg prev" href="%s.html"><span class="lbl">Zurück</span>%s</a>'
                     % (prev_t["slug"], html.escape(prev_t["title"])))
    if next_t:
        pager.append('<a class="pg next" href="%s.html"><span class="lbl">Weiter</span>%s</a>'
                     % (next_t["slug"], html.escape(next_t["title"])))
    doc = HEAD.format(
        title="%s — Deutsch lesen" % html.escape(t["title"]),
        desc=html.escape("Deutscher Text für B2: %s (%d Wörter) mit Wortschatz und Aussprache."
                         % (t["title"], t["word_count"])),
        base=base, audio="../assets/audio/%s.mp3" % t["slug"], ver=asset_version(),
    )
    doc += """<main>
<article>
  <p class="kicker">Tag {day} &middot; {date}</p>
  <h1>{title}</h1>
  <p class="meta">{count} Wörter &middot; ca. {minutes} Min. Lesezeit</p>
  <div class="text" lang="de">
{paras}
  </div>
  <section class="woerter">
    <h2>Wörter, die sich lohnen</h2>
    <p class="hint">Tippen Sie ein Wort an, um es zu hören.<br><span lang="ar" dir="rtl">دوس على أي كلمة في النص أو في القائمة تسمع نطقها بالألماني.</span></p>
    <ul class="vlist">
{vocab}
    </ul>
  </section>
</article>
<nav class="pager">
{pager}
</nav>
</main>
""".format(day=day["day"], date=de_date(day["date"]), title=html.escape(t["title"]),
           count=t["word_count"], minutes=t["minutes"], paras=paras, vocab=vocab,
           pager="\n".join(pager))
    doc += FOOT.format(base=base, ver=asset_version())
    path = TEXTS_DIR / ("%s.html" % t["slug"])
    path.write_text(doc, encoding="utf-8")
    return path


def build_index(days):
    base = ""
    blocks = []
    all_texts = [(d, t) for d in days for t in d["texts"]]
    for day in reversed(days):
        rows = "\n".join(
            '    <li><a href="%s"><span class="tt">%s</span>'
            '<span class="nn">%d Wörter</span></a></li>'
            % (t["url"], html.escape(t["title"]), t["word_count"])
            for t in day["texts"]
        )
        blocks.append(
            '<section class="dayblock">\n'
            '  <h2 class="day">Tag %d <span class="sep">&middot;</span> %s</h2>\n'
            '  <ul class="tlist">\n%s\n  </ul>\n</section>'
            % (day["day"], de_date(day["date"]), rows)
        )
    doc = HEAD.format(
        title="Deutsch lesen — Texte für B2",
        desc="Jeden Tag drei neue deutsche Texte für B2, mit Wortschatz und Aussprache zum Antippen.",
        base=base, audio="", ver=asset_version(),
    )
    doc += """<main>
<section class="intro">
  <h1>Deutsch lesen</h1>
  <p class="lead">Jeden Tag drei neue Texte. Kurz, ruhig, zum Lesen und Hören.</p>
  <p class="hint" lang="ar" dir="rtl">كل يوم ٣ نصوص ألمانية جديدة. دوس على أي كلمة تسمع نطقها.</p>
</section>
{blocks}
</main>
""".format(blocks="\n".join(blocks))
    doc += FOOT.format(base=base, ver=asset_version())
    (ROOT / "index.html").write_text(doc, encoding="utf-8")


def load_timings():
    f = AUDIO / "_timings.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def main():
    TEXTS_DIR.mkdir(parents=True, exist_ok=True)
    AUDIO.mkdir(parents=True, exist_ok=True)
    timings = load_timings()
    days = load_days()
    flat = [(d, t) for d in days for t in d["texts"]]
    total = 0
    for i, (d, t) in enumerate(flat):
        prev_t = flat[i - 1][1] if i > 0 else None
        next_t = flat[i + 1][1] if i + 1 < len(flat) else None
        build_text_page(t, d, prev_t, next_t, timings.get(t["slug"], {}))
        total += 1
    build_index(days)
    keep = {"%s.html" % t["slug"] for _, t in flat}
    for old in TEXTS_DIR.glob("*.html"):
        if old.name not in keep:
            old.unlink()
            print("removed stale page", old.name)
    print("built %d text pages + index" % total)
    for d in days:
        counts = ", ".join(str(t["word_count"]) for t in d["texts"])
        print("  Tag %d (%s): %d Texte — Wörter: %s" % (d["day"], d["date"], len(d["texts"]), counts))


if __name__ == "__main__":
    main()
