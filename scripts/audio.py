#!/usr/bin/env python3
"""Build one small German pronunciation file per text.

Primary engine: Piper (free, offline neural TTS, voice de_DE-thorsten-high).
Fallback engine: edge-tts (de-DE-KatjaNeural) if the Piper model is missing.

Every distinct word of a text becomes one short segment inside a single MP3 for
that text; each word's start/end offsets go to assets/audio/_timings.json and
into the page, so a tap jumps straight to the word.

Usage:
    python3 scripts/audio.py            # build missing/outdated sprites
    python3 scripts/audio.py --force    # rebuild everything
"""
import asyncio
import io
import json
import pathlib
import subprocess
import sys
import wave

import numpy as np

from build import ROOT, AUDIO, audio_key, load_days, words_in

PIPER_MODEL = pathlib.Path("/workspace/data/piper/de_DE-thorsten-high.onnx")
PIPER_CONFIG = pathlib.Path("/workspace/data/piper/de_DE-thorsten-high.onnx.json")
EDGE_VOICE = "de-DE-KatjaNeural"
BITRATE = "48k"
HEAD_MS = 140
TAIL_MS = 240
PEAK = 0.9
TIMINGS = AUDIO / "_timings.json"

_voice = None


def piper_voice():
    global _voice
    if _voice is None:
        from piper import PiperVoice
        _voice = PiperVoice.load(str(PIPER_MODEL), config_path=str(PIPER_CONFIG))
    return _voice


def synth_piper(text):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        piper_voice().synthesize_wav(text, f)
    buf.seek(0)
    with wave.open(buf) as f:
        sr = f.getframerate()
        data = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
    return data, sr


async def synth_edge(text):
    import edge_tts
    tmp = pathlib.Path("/tmp") / "edge-word.mp3"
    await edge_tts.Communicate(text, EDGE_VOICE, rate="+0%").save(str(tmp))
    raw = subprocess.run(["ffmpeg", "-v", "quiet", "-i", str(tmp), "-ar", "22050", "-ac", "1",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16), 22050


def clean(data):
    """Trim leading/trailing silence and normalise the peak."""
    if data.size == 0:
        return data
    peak = int(np.abs(data).max())
    if peak == 0:
        return data
    thresh = max(120, int(peak * 0.04))
    idx = np.where(np.abs(data) > thresh)[0]
    if idx.size:
        pad = int(0.03 * 22050)
        start = max(0, idx[0] - pad)
        end = min(len(data), idx[-1] + pad)
        data = data[start:end]
    out = data.astype(np.float32) * (PEAK * 32767.0 / max(1, int(np.abs(data).max())))
    return out.astype(np.int16)


async def clip(word):
    if PIPER_MODEL.exists():
        data, sr = synth_piper(word)
    else:
        data, sr = await synth_edge(word)
    if sr != 22050:
        # resample through ffmpeg for the rare fallback path
        raw = subprocess.run(["ffmpeg", "-v", "quiet", "-f", "s16le", "-ar", str(sr), "-ac", "1",
                              "-i", "-", "-ar", "22050", "-ac", "1", "-f", "s16le", "-"],
                             input=data.tobytes(), capture_output=True, check=True).stdout
        data = np.frombuffer(raw, dtype=np.int16)
    return clean(data)


def silence(ms, sr=22050):
    return np.zeros(int(sr * ms / 1000), dtype=np.int16)


def text_words(text):
    seen, order = set(), []
    for para in text["paragraphs"]:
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


def build_text(text):
    out = AUDIO / ("%s.mp3" % text["slug"])
    words = text_words(text)
    pcm = []
    timings = {}
    missing = []
    pos = 0
    for key, word in words:
        try:
            data = asyncio.get_event_loop().run_until_complete(clip(word)) if False else _clip_sync(word)
        except Exception as exc:
            missing.append("%s (%s)" % (word, exc))
            continue
        pcm.append(silence(HEAD_MS))
        pos += len(pcm[-1])
        start = pos
        pcm.append(data)
        pos += len(data)
        end = pos
        pcm.append(silence(TAIL_MS))
        pos += len(pcm[-1])
        timings[key] = [round(start * 1000 / 22050), round(end * 1000 / 22050)]
    if missing:
        print("  missing:", ", ".join(missing[:5]))
    if not timings:
        return None
    raw = pathlib.Path("/tmp") / ("%s.raw" % text["slug"])
    raw.write_bytes(np.concatenate(pcm).tobytes())
    subprocess.run(["ffmpeg", "-v", "quiet", "-y", "-f", "s16le", "-ar", "22050", "-ac", "1",
                    "-i", str(raw), "-c:a", "libmp3lame", "-b:a", BITRATE, str(out)], check=True)
    raw.unlink()
    return timings


def _clip_sync(word):
    if PIPER_MODEL.exists():
        data, sr = synth_piper(word)
    else:
        data, sr = asyncio.run(synth_edge(word))
    if sr != 22050:
        r = subprocess.run(["ffmpeg", "-v", "quiet", "-f", "s16le", "-ar", str(sr), "-ac", "1",
                            "-i", "-", "-ar", "22050", "-ac", "1", "-f", "s16le", "-"],
                           input=data.tobytes(), capture_output=True, check=True)
        data = np.frombuffer(r.stdout, dtype=np.int16)
    return clean(data)


def human(p):
    return "%.0f KB" % (p.stat().st_size / 1024)


def main():
    force = "--force" in sys.argv
    AUDIO.mkdir(parents=True, exist_ok=True)
    all_timings = json.loads(TIMINGS.read_text(encoding="utf-8")) if TIMINGS.exists() else {}
    engine = "piper" if PIPER_MODEL.exists() else "edge-tts"
    print("engine:", engine, flush=True)
    for day in load_days():
        for text in day["texts"]:
            sprite = AUDIO / ("%s.mp3" % text["slug"])
            if not force and sprite.exists() and sprite.stat().st_size > 20000 and text["slug"] in all_timings:
                print("  %-46s %3d words  %s (cached)" % (text["slug"], len(all_timings[text["slug"]]), human(sprite)))
                continue
            t = build_text(text)
            if t:
                all_timings[text["slug"]] = t
                TIMINGS.write_text(json.dumps(all_timings, ensure_ascii=False), encoding="utf-8")
                print("  %-46s %3d words  %s" % (text["slug"], len(t), human(sprite)), flush=True)
    TIMINGS.write_text(json.dumps(all_timings, ensure_ascii=False), encoding="utf-8")
    print("audio: %d text sprites" % len(all_timings))


if __name__ == "__main__":
    main()
