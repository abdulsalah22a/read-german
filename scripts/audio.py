#!/usr/bin/env python3
"""Build one small pronunciation audio file per text (edge-tts, free, no API key).

Every distinct word of a text becomes one short segment inside a single MP3 for
that text; the word's start/end offsets are stored in assets/audio/_timings.json
and written into the page, so a tap jumps straight to the word. This keeps the
site to one audio file per text instead of hundreds of tiny files.

Usage:
    python3 scripts/audio.py            # build missing/outdated sprites
    python3 scripts/audio.py --force    # rebuild everything
"""
import asyncio
import json
import pathlib
import subprocess
import sys

import edge_tts

from build import ROOT, AUDIO, audio_key, load_days

VOICES = ["de-DE-KatjaNeural", "de-DE-TanjaNeural", "de-DE-ConradNeural"]
RATE = "-8%"
SR = 24000
HEAD_MS = 130
TAIL_MS = 220
BITRATE = "32k"
CACHE = pathlib.Path("/tmp/wordmp3")          # per-word source clips, reused between runs
TIMINGS = AUDIO / "_timings.json"


async def synth_word(word, path, sem):
    async with sem:
        if path.exists() and path.stat().st_size > 800:
            return True
        for attempt in range(4):
            for voice in VOICES:
                try:
                    tmp = path.with_suffix(".part")
                    await edge_tts.Communicate(word, voice, rate=RATE).save(str(tmp))
                    if tmp.exists() and tmp.stat().st_size > 800:
                        tmp.replace(path)
                        return True
                    if tmp.exists():
                        tmp.unlink()
                except Exception:
                    continue
            await asyncio.sleep(1.5 * (attempt + 1))
        return False


def decode(path):
    """Trim silence from a clip and return raw 24 kHz mono s16 PCM."""
    cmd = ["ffmpeg", "-v", "quiet", "-i", str(path),
           "-af", ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.02,"
                   "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.02,areverse"),
           "-ar", str(SR), "-ac", "1", "-f", "s16le", "-"]
    return subprocess.run(cmd, capture_output=True, check=True).stdout


def silence(ms):
    return b"\x00\x00" * int(SR * ms / 1000)


def text_words(text):
    """Distinct words of one text, in order of appearance, plus its vocabulary entries."""
    seen, order = set(), []
    for para in text["paragraphs"]:
        from build import words_in
        for w in words_in(para):
            k = audio_key(w)
            if k not in seen:
                seen.add(k)
                order.append((k, w))
    for w, _ in text["woerter"]:
        k = audio_key(w)
        if k not in seen:
            seen.add(k)
            order.append((k, w))
    return order


async def build_text(text, sem, force):
    out = AUDIO / ("%s.mp3" % text["slug"])
    words = text_words(text)
    clips = []
    missing = []
    for key, word in words:
        path = CACHE / ("%s.mp3" % key)
        ok = await synth_word(word, path, sem)
        if not ok:
            missing.append(word)
            continue
        clips.append((key, decode(path)))
    if missing:
        print("  missing audio for:", ", ".join(missing[:8]))
    if not clips:
        return None

    pcm = bytearray()
    timings = {}
    for key, data in clips:
        pcm += silence(HEAD_MS)
        start = len(pcm) // 2
        pcm += data
        end = len(pcm) // 2
        pcm += silence(TAIL_MS)
        timings[key] = [round(start * 1000 / SR), round(end * 1000 / SR)]

    tmp_wav = pathlib.Path("/tmp") / ("%s.raw" % text["slug"])
    tmp_wav.write_bytes(bytes(pcm))
    cmd = ["ffmpeg", "-v", "quiet", "-y", "-f", "s16le", "-ar", str(SR), "-ac", "1",
           "-i", str(tmp_wav), "-c:a", "libmp3lame", "-b:a", BITRATE, str(out)]
    subprocess.run(cmd, check=True)
    tmp_wav.unlink()
    return timings


async def run(force):
    AUDIO.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(6)
    all_timings = json.loads(TIMINGS.read_text(encoding="utf-8")) if TIMINGS.exists() else {}
    for day in load_days():
        for text in day["texts"]:
            sprite = AUDIO / ("%s.mp3" % text["slug"])
            if not force and sprite.exists() and sprite.stat().st_size > 20000 and text["slug"] in all_timings:
                print("  %-46s %5d Wörter-Audio  %s (cached)" % (
                    text["slug"], len(all_timings[text["slug"]]), human(sprite)))
                continue
            t = await build_text(text, sem, force)
            if t:
                all_timings[text["slug"]] = t
                print("  %-46s %5d Wörter-Audio  %s" % (
                    text["slug"], len(t), human(AUDIO / ("%s.mp3" % text["slug"]))))
    TIMINGS.write_text(json.dumps(all_timings, ensure_ascii=False), encoding="utf-8")
    print("audio: %d text sprites" % len(all_timings))


def human(p):
    n = p.stat().st_size
    return "%.0f KB" % (n / 1024)


if __name__ == "__main__":
    asyncio.run(run("--force" in sys.argv))
