"""SpeakTrack AI - hybrid speech measurement and scoring (audio + transcript).

Pure Python + numpy, no Streamlit or Databricks imports, so the same file can be
used by the app and by a Databricks notebook/job.

What is measured, and from where
--------------------------------
* Audio signal (WAV)      -> speaking span, silences/pauses, loudness dynamics, audio quality
* Word timestamps (ASR)   -> pauses aligned to words, pace consistency (optional)
* Transcript text         -> filler words, verbal repetitions, word count

Scores replaced when measurable (rubric scales match the existing analysis job):
    fluency      /20  pace (6) + pause control (8) + pace consistency (3) + delivery dynamics (3)
    filler_words /15  filler rate per 100 words
    repetition   /15  blend of measured repetition rate and the job's own score
Grammar, vocabulary, clarity and confidence stay exactly as the analysis job produced them.
"""
from __future__ import annotations

import copy
import math
import os
import re
import wave
from datetime import datetime, timezone

import numpy as np

VERSION = "audio+transcript-v1"

# Pause thresholds in seconds (configurable, never hard-coded in logic).
PAUSE_SHORT = float(os.getenv("SPEAKTRACK_PAUSE_SHORT", "0.5"))
PAUSE_MEDIUM = float(os.getenv("SPEAKTRACK_PAUSE_MEDIUM", "1.5"))
PAUSE_LONG = float(os.getenv("SPEAKTRACK_PAUSE_LONG", "3.0"))

MIN_WORDS_FOR_SCORING = 30
MIN_SECONDS_FOR_SCORING = 20.0
REPETITION_MEASURED_WEIGHT = 0.6  # measured vs the analysis job's own repetition score

HARD_FILLERS = {"um", "uh", "uhm", "umm", "uhh", "er", "erm", "ah", "ahh", "hmm", "hm", "mm", "mmm", "eh"}
FILLER_PHRASES = {("you", "know"), ("i", "mean")}
# Reported for context only; they are often legitimate words, so they never reduce a score.
SOFT_FILLER_CANDIDATES = {"like", "actually", "basically", "literally", "honestly"}
LEGIT_DOUBLES = {"had", "that"}

_TOKEN = re.compile(r"[a-z]+(?:'[a-z]+)?")


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def _round(value, digits=2):
    if value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(value) or math.isinf(value) else round(value, digits)


def _runs(mask):
    """Run-length encode a boolean array -> [(value, start, end_exclusive)]."""
    if len(mask) == 0:
        return []
    change = np.flatnonzero(np.diff(mask.astype(np.int8))) + 1
    starts = np.concatenate(([0], change))
    ends = np.concatenate((change, [len(mask)]))
    return [(bool(mask[s]), int(s), int(e)) for s, e in zip(starts, ends)]


# --------------------------------------------------------------------------
# Audio analysis
# --------------------------------------------------------------------------
def read_wav(path):
    with wave.open(path, "rb") as handle:
        rate, width, channels = handle.getframerate(), handle.getsampwidth(), handle.getnchannels()
        frames = handle.readframes(handle.getnframes())
    if width != 2:
        raise ValueError("Only 16-bit PCM WAV audio is supported")
    samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples, rate


def analyze_audio(path):
    """Measure speech timing and loudness directly from the audio signal."""
    y, rate = read_wav(path)
    if len(y) < rate:
        raise ValueError("Audio is shorter than one second")
    frame, hop = int(0.04 * rate), int(0.02 * rate)
    count = 1 + (len(y) - frame) // hop
    squares = np.concatenate(([0.0], np.cumsum(y.astype(np.float64) ** 2)))
    starts = np.arange(count) * hop
    rms = np.sqrt((squares[starts + frame] - squares[starts]) / frame)
    db = 20.0 * np.log10(np.maximum(rms, 1e-6))

    floor_db, peak_db = float(np.percentile(db, 10)), float(np.percentile(db, 90))
    threshold = max(floor_db + 8.0, peak_db - 30.0)
    voiced = db > threshold

    hop_s = hop / rate
    # Bridge very short dips (stop consonants) and drop very short blips (clicks).
    fill_frames, blip_frames = max(1, int(0.12 / hop_s)), max(1, int(0.08 / hop_s))
    for value, s, e in _runs(voiced):
        if not value and (e - s) < fill_frames and s > 0 and e < len(voiced):
            voiced[s:e] = True
    for value, s, e in _runs(voiced):
        if value and (e - s) < blip_frames:
            voiced[s:e] = False

    segments = [(s, e) for value, s, e in _runs(voiced) if value]
    duration = len(y) / rate
    if not segments:
        return {"duration_seconds": _round(duration), "speaking_span_seconds": 0.0, "voiced_seconds": 0.0,
                "speech_ratio": 0.0, "audio_pauses": [], "volume_variation_db": None,
                "snr_db": _round(peak_db - floor_db), "reliability": "low"}

    first, last = segments[0][0] * hop_s, segments[-1][1] * hop_s
    span = max(last - first, 0.0)
    voiced_seconds = sum(e - s for s, e in segments) * hop_s
    pauses = [(segments[i + 1][0] - segments[i][1]) * hop_s for i in range(len(segments) - 1)]

    # Loudness dynamics: spread of average loudness across one-second blocks of speech.
    block = int(1.0 / hop_s)
    levels = []
    for b in range(0, len(db) - block + 1, block):
        mask = voiced[b:b + block]
        if mask.sum() >= block // 2:
            levels.append(float(db[b:b + block][mask].mean()))
    volume_variation = float(np.std(levels)) if len(levels) >= 5 else None

    snr = peak_db - floor_db
    return {
        "duration_seconds": _round(duration),
        "speech_start_seconds": _round(first),
        "speech_end_seconds": _round(last),
        "speaking_span_seconds": _round(span),
        "voiced_seconds": _round(voiced_seconds),
        "speech_ratio": _round(voiced_seconds / span) if span > 0 else 0.0,
        "audio_pauses": [round(p, 3) for p in pauses if p >= PAUSE_SHORT],
        "volume_variation_db": _round(volume_variation),
        "snr_db": _round(snr),
        "reliability": "ok" if snr >= 12.0 else "low",
    }


# --------------------------------------------------------------------------
# Word timestamps from an ASR result (best effort across result shapes)
# --------------------------------------------------------------------------
def extract_words(result):
    """Return [(text, start, end, probability_or_None)] from an ASR result object or dict."""

    def get(obj, *names):
        for name in names:
            value = obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)
            if value is not None:
                return value
        return None

    candidates = []
    top = get(result, "words")
    if top:
        candidates.append(top)
    segments = get(result, "segments")
    if segments:
        nested = []
        try:
            for seg in segments:
                inner = get(seg, "words")
                if inner:
                    nested.extend(inner)
        except TypeError:
            nested = []
        if nested:
            candidates.append(nested)

    for candidate in candidates:
        words = []
        try:
            for item in candidate:
                text = get(item, "word", "text", "token")
                start = get(item, "start", "start_time", "begin")
                end = get(item, "end", "end_time", "stop")
                prob = get(item, "probability", "prob", "confidence")
                if text is None or start is None or end is None:
                    continue
                text = str(text).strip()
                start, end = float(start), float(end)
                if text and end >= start:
                    words.append((text, start, end, None if prob is None else float(prob)))
        except (TypeError, ValueError):
            continue
        if words:
            return sorted(words, key=lambda w: w[1])
    return []


# --------------------------------------------------------------------------
# Transcript text measures
# --------------------------------------------------------------------------
def tokenize(text):
    return _TOKEN.findall((text or "").lower())


def count_fillers(tokens):
    hard = sum(1 for t in tokens if t in HARD_FILLERS)
    phrases = sum(1 for a, b in zip(tokens, tokens[1:]) if (a, b) in FILLER_PHRASES)
    soft = sum(1 for t in tokens if t in SOFT_FILLER_CANDIDATES)
    return hard + phrases, soft


def count_repetitions(tokens):
    """Immediate word repeats ("we we") and restarted phrases ("we will ... we will") within 4 words."""
    content = [t for t in tokens if t not in HARD_FILLERS]
    repeats = restarts = 0
    for i in range(1, len(content)):
        if content[i] == content[i - 1] and content[i] not in LEGIT_DOUBLES:
            repeats += 1
    i = 0
    while i < len(content) - 3:
        pair = (content[i], content[i + 1])
        if pair[0] != pair[1] and any((content[j], content[j + 1]) == pair
                                      for j in range(i + 2, min(i + 5, len(content) - 1))):
            restarts += 1
            i += 2
        else:
            i += 1
    return repeats + restarts


def _pause_buckets(durations):
    short = sum(1 for d in durations if PAUSE_SHORT <= d < PAUSE_MEDIUM)
    medium = sum(1 for d in durations if PAUSE_MEDIUM <= d < PAUSE_LONG)
    long_ = sum(1 for d in durations if d >= PAUSE_LONG)
    return short, medium, long_


# --------------------------------------------------------------------------
# Combined metrics
# --------------------------------------------------------------------------
def build_speech_metrics(audio, transcript, words=None):
    """Combine audio measurements, word timestamps and transcript text into one metrics dict."""
    tokens = tokenize(transcript)
    content_tokens = [t for t in tokens if t not in HARD_FILLERS]
    word_count = len(content_tokens)
    fillers, soft = count_fillers(tokens)
    repetitions = count_repetitions(tokens)

    span = float(audio.get("speaking_span_seconds") or 0.0)
    voiced = float(audio.get("voiced_seconds") or 0.0)
    pace_variation = None
    pause_source = None
    pauses = None
    rate_span = span

    words = words or []
    if len(words) >= MIN_WORDS_FOR_SCORING:
        gaps = [words[i + 1][1] - words[i][2] for i in range(len(words) - 1)]
        pauses = [g for g in gaps if g >= PAUSE_SHORT]
        pause_source = "word_timestamps"
        word_span = words[-1][2] - words[0][1]
        if word_span > 0:
            span = word_span
            rate_span = word_span
        # Pace consistency: variation of words-per-window across 15-second windows.
        origin, window = words[0][1], 15.0
        windows = int(word_span // window)
        if windows >= 3:
            counts = [0] * windows
            for text, start, _end, _p in words:
                if text.lower().strip(".,!?") in HARD_FILLERS:
                    continue
                index = int((start - origin) // window)
                if 0 <= index < windows:
                    counts[index] += 1
            mean = float(np.mean(counts))
            if mean > 0:
                pace_variation = float(np.std(counts) / mean)
    elif audio.get("reliability") == "ok":
        pauses = list(audio.get("audio_pauses") or [])
        pause_source = "audio_energy"

    short = medium = long_ = None
    pause_total = None
    longest = None
    if pauses is not None:
        short, medium, long_ = _pause_buckets(pauses)
        pause_total = sum(pauses)
        longest = max(pauses) if pauses else 0.0

    minutes = rate_span / 60.0 if rate_span > 0 else None
    probabilities = [w[3] for w in words if w[3] is not None]

    metrics = {
        "version": VERSION,
        "word_count": word_count,
        "duration_seconds": audio.get("duration_seconds"),
        "speaking_span_seconds": _round(rate_span),
        "speech_ratio": audio.get("speech_ratio"),
        "words_per_minute": _round(word_count / minutes, 1) if minutes else None,
        "articulation_rate_wpm": _round(word_count / (voiced / 60.0), 1) if voiced > 0 else None,
        "filler_word_count": fillers,
        "filler_rate_per_100_words": _round(fillers / word_count * 100, 2) if word_count else None,
        "possible_filler_candidates": soft,
        "repetition_count": repetitions,
        "repetition_rate_per_100_words": _round(repetitions / word_count * 100, 2) if word_count else None,
        "pause_source": pause_source,
        "pause_count": None if pauses is None else len(pauses),
        "short_pause_count": short,
        "medium_pause_count": medium,
        "long_pause_count": long_,
        "pause_seconds_total": _round(pause_total),
        "longest_pause_seconds": _round(longest),
        "medium_pauses_per_minute": _round(medium / minutes) if (minutes and medium is not None) else None,
        "long_pauses_per_minute": _round(long_ / minutes) if (minutes and long_ is not None) else None,
        "pace_variation": _round(pace_variation),
        "volume_variation_db": audio.get("volume_variation_db"),
        "audio_snr_db": audio.get("snr_db"),
        "audio_reliability": audio.get("reliability"),
        "has_word_timestamps": bool(words),
        "asr_mean_word_confidence": _round(float(np.mean(probabilities)), 3) if probabilities else None,
    }
    return metrics


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------
def _score_filler(rate):
    """15 points. Full marks up to 0.5 fillers per 100 words; zero at 6 per 100."""
    if rate is None:
        return None
    return 15.0 if rate <= 0.5 else 15.0 * _clamp((6.0 - rate) / 5.5)


def _score_repetition(rate):
    """15 points. Full marks at 0 repetitions; zero at 6 per 100 words."""
    if rate is None:
        return None
    return 15.0 * _clamp(1.0 - rate / 6.0)


def _score_fluency(m):
    """20 points from the components that could be measured; scaled up if one is unavailable."""
    parts = {}
    wpm = m.get("words_per_minute")
    if wpm is not None:
        if wpm < 110:
            pace = _clamp((wpm - 70.0) / 40.0)
        elif wpm > 170:
            pace = _clamp((220.0 - wpm) / 50.0)
        else:
            pace = 1.0
        parts["pace"] = (6.0 * pace, 6.0)
    if m.get("medium_pauses_per_minute") is not None and m.get("long_pauses_per_minute") is not None:
        load = 0.5 * m["medium_pauses_per_minute"] + 1.5 * m["long_pauses_per_minute"]
        parts["pause_control"] = (8.0 * (1.0 - _clamp(load / 4.0)), 8.0)
    if m.get("pace_variation") is not None:
        parts["pace_consistency"] = (3.0 * (1.0 - _clamp((m["pace_variation"] - 0.15) / 0.30)), 3.0)
    if m.get("volume_variation_db") is not None and m.get("audio_reliability") == "ok":
        parts["delivery_dynamics"] = (3.0 * _clamp((m["volume_variation_db"] - 1.0) / 2.0), 3.0)
    available = sum(maximum for _s, maximum in parts.values())
    if available < 10.0 or "pace" not in parts:  # need pace plus at least one more component
        return None, parts
    earned = sum(score for score, _m in parts.values())
    return 20.0 * earned / available, parts


def compute_scores(m):
    """Return measured category scores, or eligible=False with a reason."""
    words = m.get("word_count") or 0
    span = m.get("speaking_span_seconds") or 0.0
    if words < MIN_WORDS_FOR_SCORING or span < MIN_SECONDS_FOR_SCORING:
        return {"eligible": False, "reason": "Recording too short for reliable measurement"}
    fluency, parts = _score_fluency(m)
    filler = _score_filler(m.get("filler_rate_per_100_words"))
    repetition = _score_repetition(m.get("repetition_rate_per_100_words"))
    return {
        "eligible": True,
        "fluency": None if fluency is None else round(fluency, 1),
        "filler_words": None if filler is None else round(filler, 1),
        "repetition_measured": None if repetition is None else round(repetition, 1),
        "components": {name: {"score": round(score, 1), "max": maximum} for name, (score, maximum) in parts.items()},
    }


# --------------------------------------------------------------------------
# Merge measured results into a saved analysis record
# --------------------------------------------------------------------------
def _raw(entry):
    if isinstance(entry, dict):
        for key in ("score", "value"):
            if key in entry:
                entry = entry[key]
                break
        else:
            return None
    try:
        return float(entry)
    except (TypeError, ValueError):
        return None


def _set_score(scores, key, value, basis):
    entry = scores[key]
    if isinstance(entry, dict):
        updated = dict(entry)
        target = "score" if "score" in updated or "value" not in updated else "value"
        updated[target] = value
        updated["basis"] = basis
        scores[key] = updated
    else:
        scores[key] = value


def _first_key(mapping, names):
    return next((n for n in names if n in mapping and _raw(mapping[n]) is not None), None)


def refine_analysis(analysis, speech):
    """Return an updated copy of `analysis` using measured audio + transcript results, or None if nothing applies."""
    if not isinstance(analysis, dict) or "scoring" in analysis or not isinstance(analysis.get("scores"), dict):
        return None
    result = compute_scores(speech)
    if not result.get("eligible"):
        return None

    refined = copy.deepcopy(analysis)
    scores = refined["scores"]
    original = {}
    delta = 0.0
    basis = "measured from audio and transcript"

    plan = [
        (("fluency",), result.get("fluency"), 1.0),
        (("filler_words", "filler_word_control"), result.get("filler_words"), 1.0),
        (("repetition", "repetitions"), result.get("repetition_measured"), REPETITION_MEASURED_WEIGHT),
    ]
    for names, measured, weight in plan:
        key = _first_key(scores, names)
        if key is None or measured is None:
            continue
        old = _raw(scores[key])
        new = round(weight * measured + (1.0 - weight) * old, 1)
        original[key] = old
        delta += new - old
        _set_score(scores, key, new, basis)
    if not original:
        return None

    old_overall = _raw(analysis.get("overall_score"))
    if old_overall is not None:
        refined["overall_score"] = round(_clamp(old_overall + delta, 0.0, 100.0), 1)
        label = analysis.get("performance_level")
        if label in {"Beginner", "Intermediate", "Advanced"}:
            overall = refined["overall_score"]
            refined["performance_level"] = "Beginner" if overall < 50 else "Intermediate" if overall < 75 else "Advanced"

    metrics = refined.get("metrics") if isinstance(refined.get("metrics"), dict) else {}
    for key in ("words_per_minute", "articulation_rate_wpm", "filler_word_count", "possible_filler_candidates",
                "repetition_count", "pause_count", "short_pause_count", "medium_pause_count", "long_pause_count",
                "longest_pause_seconds", "pace_variation", "volume_variation_db", "speech_ratio"):
        if speech.get(key) is not None:
            metrics[key] = speech[key]
    refined["metrics"] = metrics

    refined["scoring"] = {
        "method": VERSION,
        "refined_at": datetime.now(timezone.utc).isoformat(),
        "measured_categories": sorted(original),
        "original_scores": original,
        "original_overall_score": old_overall,
        "components": result.get("components", {}),
        "pause_source": speech.get("pause_source"),
        "audio_reliability": speech.get("audio_reliability"),
        "asr_mean_word_confidence": speech.get("asr_mean_word_confidence"),
    }
    return refined
