"""
SpeakTrack AI - Speech Measurement Extraction V2

Extract measurable evidence from audio and transcripts
for the independent V2 communication scoring engine.
"""

import re
import math
import json
from collections import Counter
from datetime import datetime, timezone


VERSION = "measurements-v2.1"

MIN_WORDS = 30
MIN_DURATION_SECONDS = 20.0


# ==========================================
# TRANSCRIPT PREPROCESSING
# ==========================================

def normalize_transcript(transcript):

    if transcript is None:
        return ""

    if not isinstance(transcript, str):
        raise TypeError("Transcript must be a string")

    transcript = transcript.replace("’", "'")

    transcript = re.sub(r"\s+", " ", transcript)

    return transcript.strip()


def tokenize_transcript(transcript):

    transcript = normalize_transcript(transcript)

    return re.findall(
        r"[a-zA-Z]+(?:'[a-zA-Z]+)?",
        transcript.lower()
    )


def split_sentences(transcript):

    transcript = normalize_transcript(transcript)

    sentences = re.split(r"(?<=[.!?])\s+", transcript)

    return [
        sentence.strip()
        for sentence in sentences
        if sentence.strip()
    ]


# ==========================================
# BASIC TRANSCRIPT MEASUREMENTS
# ==========================================

def extract_transcript_metrics(transcript):

    normalized = normalize_transcript(transcript)

    tokens = tokenize_transcript(normalized)

    sentences = split_sentences(normalized)

    word_count = len(tokens)

    unique_word_count = len(set(tokens))

    word_frequency = Counter(tokens)

    return {
        "measurement_version": VERSION,
        "normalized_transcript": normalized,
        "word_count": word_count,
        "unique_word_count": unique_word_count,
        "sentence_count": len(sentences),
        "sentence_boundaries_available": bool(
            re.search(r"[.!?]", normalized)
        ),
        "lexical_diversity": round(
            unique_word_count / word_count, 4
        ) if word_count else None,
        "average_sentence_length": round(
            word_count / len(sentences), 2
        ) if sentences else None,
        "word_frequency": dict(word_frequency),
        "eligible": word_count >= MIN_WORDS,
        "measured_at": datetime.now(
            timezone.utc
        ).isoformat()
    }

# ==========================================
# GRAMMAR MEASUREMENT EXTRACTION
# ==========================================

GRAMMAR_RULES = {
    "ARTICLE_ADJECTIVE_OF",
    "MD_BASEFORM",
    "IS_VBZ",
    "A_NNS",
    "MANY_NN",
    "IT_VBZ",
    "CD_NN",
    "BEEN_PART_AGREEMENT",
    "A_RB_NN",
    "THERE_RE_MANY",
    "BASE_FORM",
    "HE_VERB_AGR",
    "AGREEMENT_SENT_START"
}

REPETITION_RULES = {
    "ENGLISH_WORD_REPEAT_RULE",
    "PHRASE_REPETITION"
}

EXCLUDED_CATEGORIES = {
    "TYPOS",
    "PUNCTUATION",
    "CASING",
    "REDUNDANCY",
    "STYLE"
}


def classify_grammar_finding(match):

    rule_id = str(match.rule_id).upper()
    category = str(match.category).upper()
    issue_type = str(match.rule_issue_type).lower()

    # Repetition belongs to a separate scoring category

    if rule_id in REPETITION_RULES:
        return "repetition"

    # Exclude writing-related findings

    if (
        category in EXCLUDED_CATEGORIES
        or issue_type in {
            "misspelling",
            "style",
            "typographical"
        }
    ):
        return "excluded"

    # Known grammatical error candidates

    if rule_id in GRAMMAR_RULES:
        return "grammar_candidate"

    # Unrecognized findings require verification

    return "requires_review"


def extract_grammar_metrics(transcript, grammar_tool):

    normalized = normalize_transcript(transcript)

    basic_metrics = extract_transcript_metrics(
        normalized
    )

    if basic_metrics["word_count"] < MIN_WORDS:
        return {
            "status": "INSUFFICIENT_DATA",
            "grammar_errors": None,
            "structure_errors": None,
            "tense_errors": None
        }

    try:
        matches = grammar_tool.check(normalized)

    except Exception as e:
        return {
            "status": "FAILED",
            "grammar_errors": None,
            "structure_errors": None,
            "tense_errors": None,
            "error": str(e)
        }

    findings = {
        "grammar_candidate": [],
        "repetition": [],
        "excluded": [],
        "requires_review": []
    }

    seen = set()

    for match in matches:

        classification = classify_grammar_finding(
            match
        )

        finding_key = (
            match.rule_id,
            match.offset,
            match.error_length
        )

        if finding_key in seen:
            continue

        seen.add(finding_key)

        finding = {
            "rule_id": match.rule_id,
            "category": str(match.category),
            "issue_type": match.rule_issue_type,
            "error_text": normalized[
                match.offset:
                match.offset + match.error_length
            ],
            "message": match.message,
            "suggestions": list(
                match.replacements[:3]
            ),
            "offset": match.offset,
            "error_length": match.error_length
        }

        findings[classification].append(finding)

    return {
        "status": "PARTIAL",
        "measurement_version": VERSION,
        "word_count": basic_metrics["word_count"],
        "sentence_count": basic_metrics[
            "sentence_count"
        ],
        "total_findings": len(matches),

        "grammar_candidate_count": len(
            findings["grammar_candidate"]
        ),

        # Final error counts require contextual validation

        "grammar_errors": None,
        "structure_errors": None,
        "tense_errors": None,

        "repetition_findings": len(
            findings["repetition"]
        ),

        "excluded_findings": len(
            findings["excluded"]
        ),

        "review_findings": len(
            findings["requires_review"]
        ),

        "evidence": findings,

        "measured_at": datetime.now(
            timezone.utc
        ).isoformat()
    }
CONTEXTUAL_MODEL = "openai/gpt-oss-120b"

VALID_GRAMMAR_CATEGORIES = {
    "grammar",
    "structure",
    "tense"
}


def analyze_contextual_grammar(
    transcript,
    groq_client,
    system_prompt,
    model=CONTEXTUAL_MODEL
):
    normalized = normalize_transcript(transcript)
    metrics = extract_transcript_metrics(normalized)

    result = {
        "status": "PARTIAL",
        "model": model,
        "word_count": metrics["word_count"],
        "sentence_count": metrics["sentence_count"],
        "grammar_errors": None,
        "structure_errors": None,
        "tense_errors": None,
        "total_errors": None,
        "evidence": [],
        "uncertain_findings": [],
        "rejected_findings": []
    }

    if metrics["word_count"] < MIN_WORDS:
        result["status"] = "INSUFFICIENT_DATA"
        return result

    try:
        response = groq_client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": json.dumps({
                        "transcript": normalized
                    })
                }
            ],
            temperature=0,
            max_completion_tokens=4096,
            response_format={"type": "json_object"}
        )

        choice = response.choices[0]

        if choice.finish_reason != "stop":
            raise ValueError("Incomplete model response")

        parsed = json.loads(choice.message.content)

        errors = parsed["errors"]
        uncertain = parsed["uncertain_findings"]

        if not isinstance(errors, list):
            raise ValueError("Invalid errors format")

        if not isinstance(uncertain, list):
            raise ValueError("Invalid uncertainty format")

        counts = {
            "grammar": 0,
            "structure": 0,
            "tense": 0
        }

        seen = set()

        for error in errors:

            if not isinstance(error, dict):
                result["rejected_findings"].append(error)
                continue

            category = str(
                error.get("category", "")
            ).strip().lower()

            original = normalize_transcript(
                error.get("original_text", "")
            )

            corrected = normalize_transcript(
                error.get("corrected_text", "")
            )

            explanation = str(
                error.get("explanation", "")
            ).strip()

            # Validate linguistic category
            if category not in VALID_GRAMMAR_CATEGORIES:
                result["rejected_findings"].append(error)
                continue

            # Validate evidence against transcript
            if not original or not _whole_excerpt(normalized, original):
                result["rejected_findings"].append(error)
                continue

            # Validate correction
            if not corrected or tokenize_transcript(original) == tokenize_transcript(corrected):
                result["rejected_findings"].append(error)
                continue

            if not explanation:
                result["rejected_findings"].append(error)
                continue

            # Prevent exact duplicate corrections
            finding_key = (
                original.lower(),
                corrected.lower()
            )

            if finding_key in seen:
                continue

            seen.add(finding_key)

            counts[category] += 1

            result["evidence"].append({
                "category": category,
                "original_text": original,
                "corrected_text": corrected,
                "explanation": explanation
            })

        result["uncertain_findings"] = uncertain

        if result["rejected_findings"]:
            result["status"] = "REQUIRES_REVIEW"
            return result

        result.update({
            "status": "PROVISIONAL",
            "grammar_errors": counts["grammar"],
            "structure_errors": counts["structure"],
            "tense_errors": counts["tense"],
            "total_errors": sum(counts.values()),
            "measured_at": datetime.now(
                timezone.utc
            ).isoformat()
        })

        return result

    except Exception as e:

        result["status"] = "FAILED"
        result["error_type"] = type(e).__name__
        result["http_status"] = getattr(
            e, "status_code", None
        )

        return result
def calculate_mattr(tokens, window_size=30):

    if window_size <= 0:
        raise ValueError("Window size must be positive")

    if len(tokens) < window_size:
        return None

    ratios = []

    for i in range(len(tokens) - window_size + 1):

        window = tokens[i:i + window_size]

        ratio = len(set(window)) / window_size

        ratios.append(ratio)

    return round(sum(ratios) / len(ratios), 4)


def extract_vocabulary_metrics(transcript):

    normalized = normalize_transcript(transcript)
    tokens = tokenize_transcript(normalized)

    word_count = len(tokens)
    unique_words = len(set(tokens))

    result = {
        "status": "PARTIAL",
        "measurement_version": VERSION,
        "word_count": word_count,
        "unique_word_count": unique_words,
        "type_token_ratio": None,
        "mattr": None,
        "mattr_window_size": 30,
        "inappropriate_word_count": None,
        "vocabulary_range_ratio": None,
        "measured_at": datetime.now(
            timezone.utc
        ).isoformat()
    }

    if word_count < MIN_WORDS:

        result["status"] = "INSUFFICIENT_DATA"

        return result

    result["type_token_ratio"] = round(
        unique_words / word_count, 4
    )

    result["mattr"] = calculate_mattr(tokens)

    return result

VOCABULARY_RANGE_MAPPING = {
    "VERY_LIMITED": 0.2,
    "LIMITED": 0.4,
    "FUNCTIONAL": 0.6,
    "VARIED": 0.8,
    "EXTENSIVE": 1.0
}


def validate_vocabulary_analysis(transcript, parsed):

    normalized = normalize_transcript(transcript)

    result = extract_vocabulary_metrics(normalized)

    result.update({
        "model": CONTEXTUAL_MODEL,
        "vocabulary_range_level": None,
        "range_explanation": None,
        "range_evidence": [],
        "evidence": [],
        "uncertain_findings": [],
        "rejected_findings": []
    })

    if result["status"] == "INSUFFICIENT_DATA":
        return result

    try:

        findings = parsed["inappropriate_words"]
        range_data = parsed["vocabulary_range"]
        uncertain = parsed["uncertain_findings"]

        if not isinstance(findings, list):
            raise ValueError("Invalid vocabulary findings")

        if not isinstance(range_data, dict):
            raise ValueError("Invalid range data")

        if not isinstance(uncertain, list):
            raise ValueError("Invalid uncertain findings")

        seen = set()

        for finding in findings:

            if not isinstance(finding, dict):
                result["rejected_findings"].append(finding)
                continue

            original = normalize_transcript(
                finding.get("original_text", "")
            )

            suggested = normalize_transcript(
                finding.get("suggested_text", "")
            )

            explanation = str(
                finding.get("explanation", "")
            ).strip()

            if (
                not original
                or not _whole_excerpt(normalized, original)
                or not suggested
                or tokenize_transcript(original) == tokenize_transcript(suggested)
                or not explanation
            ):
                result["rejected_findings"].append(
                    finding
                )
                continue

            finding_key = (
                original.lower(),
                suggested.lower()
            )

            if finding_key in seen:
                continue

            seen.add(finding_key)

            result["evidence"].append({
                "original_text": original,
                "suggested_text": suggested,
                "explanation": explanation
            })

        range_level = str(
            range_data.get("level", "")
        ).strip().upper()

        if range_level not in VOCABULARY_RANGE_MAPPING:
            raise ValueError("Invalid vocabulary range")

        range_evidence = range_data.get("evidence", [])

        if not isinstance(range_evidence, list):
            raise ValueError("Invalid range evidence")

        for excerpt in range_evidence:

            excerpt = normalize_transcript(excerpt)

            if excerpt and excerpt in normalized:

                result["range_evidence"].append(excerpt)

            else:

                result["rejected_findings"].append({
                    "invalid_range_evidence": excerpt
                })

        range_explanation = str(
            range_data.get("explanation", "")
        ).strip()

        result["uncertain_findings"] = uncertain

        if (
            result["rejected_findings"]
            or not result["range_evidence"]
            or not range_explanation
        ):
            result["status"] = "REQUIRES_REVIEW"
            return result

        result.update({
            "status": "PROVISIONAL",
            "inappropriate_word_count": len(
                result["evidence"]
            ),
            "vocabulary_range_level": range_level,
            "vocabulary_range_ratio":
                VOCABULARY_RANGE_MAPPING[range_level],
            "range_explanation": range_explanation
        })

        return result

    except Exception as e:

        result["status"] = "FAILED"
        result["error_type"] = type(e).__name__

        return result
def analyze_contextual_vocabulary(
    transcript,
    groq_client,
    system_prompt,
    model=CONTEXTUAL_MODEL
):

    normalized = normalize_transcript(transcript)

    metrics = extract_vocabulary_metrics(normalized)

    if metrics["status"] == "INSUFFICIENT_DATA":
        return metrics

    try:

        response = groq_client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": json.dumps({
                        "transcript": normalized
                    })
                }
            ],
            temperature=0,
            max_completion_tokens=4096,
            response_format={"type": "json_object"}
        )

        choice = response.choices[0]

        if choice.finish_reason != "stop":
            raise ValueError("Incomplete model response")

        parsed = json.loads(choice.message.content)

        result = validate_vocabulary_analysis(
            normalized,
            parsed
        )

        result["model"] = model

        return result

    except Exception as e:

        metrics.update({
            "status": "FAILED",
            "model": model,
            "error_type": type(e).__name__,
            "http_status": getattr(
                e, "status_code", None
            )
        })

        return metrics
def load_audio_v2(path, target_sample_rate=16000):

    import math
    import torch
    import numpy as np
    import soundfile as sf

    from scipy.signal import resample_poly

    audio, original_sample_rate = sf.read(
        path,
        dtype="float32",
        always_2d=True
    )

    # Convert to mono
    audio = audio.mean(axis=1)

    # Resample if necessary
    if original_sample_rate != target_sample_rate:

        divisor = math.gcd(
            original_sample_rate,
            target_sample_rate
        )

        audio = resample_poly(
            audio,
            target_sample_rate // divisor,
            original_sample_rate // divisor
        )

    if audio.size == 0:
        raise ValueError("Empty audio recording")

    if not np.isfinite(audio).all():
        raise ValueError("Invalid audio samples")

    wav = torch.from_numpy(
        np.ascontiguousarray(
            audio,
            dtype=np.float32
        )
    )

    return wav, target_sample_rate
def extract_audio_metrics_v2(path, vad_model):

    import time

    from silero_vad import get_speech_timestamps

    result = {
        "status": "PARTIAL",
        "measurement_version": VERSION,
        "audio_source": "silero_vad_onnx",
        "audio_reliable": False
    }

    start_time = time.perf_counter()

    try:

        wav, sample_rate = load_audio_v2(path)

        audio_duration = len(wav) / sample_rate

        result["audio_duration_seconds"] = round(
            audio_duration, 2
        )

        if audio_duration < MIN_DURATION_SECONDS:

            result["status"] = "INSUFFICIENT_DATA"
            return result

        raw_segments = get_speech_timestamps(
            wav,
            vad_model,
            sampling_rate=sample_rate,
            threshold=0.5,
            min_speech_duration_ms=250,
            min_silence_duration_ms=300,
            speech_pad_ms=30,
            return_seconds=False
        )

        if not raw_segments:

            result["status"] = "NO_SPEECH_DETECTED"
            return result

        segments = [
            {
                "start": s["start"] / sample_rate,
                "end": s["end"] / sample_rate
            }
            for s in raw_segments
        ]

        speech_duration = sum(
            s["end"] - s["start"]
            for s in segments
        )

        speaking_span = (
            segments[-1]["end"] -
            segments[0]["start"]
        )

        if speaking_span <= 0:

            result["status"] = "INVALID_SPEECH_SPAN"
            return result

        speech_ratio = speech_duration / speaking_span

        pauses = []

        for i in range(1, len(segments)):

            gap = (
                segments[i]["start"] -
                segments[i - 1]["end"]
            )

            if gap >= 0.5:
                pauses.append(gap)

        short_pauses = [
            p for p in pauses
            if 0.5 <= p < 1.5
        ]

        medium_pauses = [
            p for p in pauses
            if 1.5 <= p < 3.0
        ]

        long_pauses = [
            p for p in pauses
            if p >= 3.0
        ]

        span_minutes = speaking_span / 60

        # Initial reliability screening
        audio_reliable = (
            speech_duration >= 5
            and 0 < speech_ratio <= 1
            and len(segments) >= 1
        )

        result.update({

            "status": (
                "PROVISIONAL"
                if audio_reliable
                else "REQUIRES_REVIEW"
            ),

            "audio_reliable": audio_reliable,

            "speaking_span_seconds":
                round(speaking_span, 2),

            "speech_duration_seconds":
                round(speech_duration, 2),

            "speech_ratio":
                round(speech_ratio, 4),

            "leading_silence_seconds":
                round(segments[0]["start"], 2),

            "trailing_silence_seconds":
                round(
                    audio_duration -
                    segments[-1]["end"], 2
                ),

            "speech_segment_count":
                len(segments),

            "pause_count":
                len(pauses),

            "short_pauses":
                len(short_pauses),

            "medium_pauses":
                len(medium_pauses),

            "long_pauses":
                len(long_pauses),

            "medium_pauses_per_minute":
                round(
                    len(medium_pauses) /
                    span_minutes, 4
                ),

            "long_pauses_per_minute":
                round(
                    len(long_pauses) /
                    span_minutes, 4
                ),

            "total_pause_seconds":
                round(sum(pauses), 2),

            "average_pause_seconds":
                round(
                    sum(pauses) / len(pauses), 2
                ) if pauses else 0.0,

            "speech_segments": segments,

            "pause_durations": [
                round(p, 3)
                for p in pauses
            ],

            "processing_time_seconds":
                round(
                    time.perf_counter() -
                    start_time, 2
                ),

            "measured_at":
                datetime.now(timezone.utc).isoformat()

        })

        return result

    except Exception as e:

        result.update({
            "status": "FAILED",
            "audio_reliable": False,
            "error_type": type(e).__name__,
            "error": str(e)
        })

        return result
def parse_word_timestamps(raw_timestamps):

    if not raw_timestamps:
        return []

    try:

        parsed = (
            json.loads(raw_timestamps)
            if isinstance(raw_timestamps, str)
            else raw_timestamps
        )

    except (ValueError, TypeError):
        return []

    if not isinstance(parsed, list):
        return []

    valid_words = []

    for item in parsed:

        if not isinstance(item, dict):
            continue

        word = str(item.get("word", "")).strip()

        try:

            start = float(item["start"])
            end = float(item["end"])

        except (KeyError, TypeError, ValueError):
            continue

        if not word:
            continue

        if not math.isfinite(start):
            continue

        if not math.isfinite(end):
            continue

        if start < 0 or end <= start:
            continue

        if not tokenize_transcript(word):
            continue

        valid_words.append({
            "word": word,
            "start": start,
            "end": end,
            "prob": item.get("prob")
        })

    return sorted(
        valid_words,
        key=lambda x: x["start"]
    )
def extract_pace_consistency(
    raw_timestamps,
    expected_word_count,
    audio_duration_seconds,
    window_seconds=15
):

    import numpy as np

    result = {
        "status": "PARTIAL",
        "pace_variation": None,
        "timestamp_count": 0,
        "timestamp_coverage": None,
        "window_seconds": window_seconds,
        "window_count": 0,
        "window_wpm": [],
        "mean_window_wpm": None,
        "std_window_wpm": None,
        "measurement_source": "word_timestamps"
    }

    if window_seconds <= 0:
        raise ValueError("Invalid window duration")

    words = parse_word_timestamps(raw_timestamps)

    if not words:

        result["status"] = "TIMESTAMPS_NOT_AVAILABLE"
        return result

    result["timestamp_count"] = len(words)

    if expected_word_count <= 0:

        result["status"] = "INVALID_WORD_COUNT"
        return result

    timestamp_word_count = sum(
        len(tokenize_transcript(w["word"]))
        for w in words
    )

    coverage = (
        timestamp_word_count / expected_word_count
    )

    result["timestamp_coverage"] = round(
        coverage, 4
    )

    if not 0.9 <= coverage <= 1.1:

        result["status"] = "LOW_TIMESTAMP_ALIGNMENT"
        return result

    if any(
        w["end"] > audio_duration_seconds + 0.5
        for w in words
    ):

        result["status"] = "INVALID_TIMESTAMP_RANGE"
        return result

    first_word_start = words[0]["start"]

    last_word_end = max(
        w["end"] for w in words
    )

    speaking_span = (
        last_word_end - first_word_start
    )

    full_windows = int(
        speaking_span // window_seconds
    )

    if full_windows < 3:

        result["status"] = "INSUFFICIENT_WINDOWS"
        return result

    window_results = []

    for index in range(full_windows):

        window_start = (
            first_word_start +
            index * window_seconds
        )

        window_end = (
            window_start + window_seconds
        )

        word_count = sum(
            len(tokenize_transcript(w["word"]))
            for w in words
            if window_start <= (
                w["start"] + w["end"]
            ) / 2 < window_end
        )

        wpm = (
            word_count * 60 / window_seconds
        )

        window_results.append({
            "window": index + 1,
            "start": round(window_start, 2),
            "end": round(window_end, 2),
            "word_count": word_count,
            "wpm": round(wpm, 2)
        })

    wpm_values = [
        w["wpm"] for w in window_results
    ]

    mean_wpm = float(np.mean(wpm_values))

    std_wpm = float(np.std(wpm_values))

    if mean_wpm <= 0:

        result["status"] = "INVALID_PACE"
        return result

    pace_variation = std_wpm / mean_wpm

    result.update({

        "status": "PROVISIONAL",

        "pace_variation":
            round(pace_variation, 4),

        "window_count":
            len(window_results),

        "window_wpm":
            window_results,

        "mean_window_wpm":
            round(mean_wpm, 2),

        "std_window_wpm":
            round(std_wpm, 2),

        "measured_at":
            datetime.now(timezone.utc).isoformat()

    })

    return result
HESITATION_FILLERS = {
    "um",
    "uh",
    "uhm",
    "erm",
    "umm",
    "uhh",
    "hmm",
    "mm",
    "mmm"
}

CONTEXTUAL_FILLERS = {
    "like",
    "actually",
    "basically",
    "literally",
    "well",
    "so",
    "right",
    "okay",
    "anyway",
    "really",
    "just",
    "honestly"
}

CONTEXTUAL_FILLER_PHRASES = {
    ("you", "know"),
    ("i", "mean"),
    ("sort", "of"),
    ("kind", "of"),
    ("you", "see"),
    ("i", "guess"),
    ("you", "understand")
}
def extract_filler_candidates(transcript):

    normalized = normalize_transcript(transcript)

    matches = list(
        re.finditer(
            r"[a-zA-Z]+(?:'[a-zA-Z]+)?",
            normalized
        )
    )

    tokens = [
        match.group().lower()
        for match in matches
    ]

    word_count = len(tokens)

    result = {
        "status": "PARTIAL",
        "measurement_version": VERSION,
        "word_count": word_count,
        "hesitation_filler_count": 0,
        "contextual_candidate_count": 0,
        "filler_count": None,
        "filler_cluster_count": None,
        "hesitation_fillers": [],
        "contextual_candidates": []
    }

    if word_count < MIN_WORDS:

        result["status"] = "INSUFFICIENT_DATA"
        return result

    def build_evidence(start, end, category):

        char_start = matches[start].start()
        char_end = matches[end - 1].end()

        context_start = max(0, start - 6)
        context_end = min(word_count, end + 6)

        return {
            "text": normalized[char_start:char_end],
            "category": category,
            "token_start": start,
            "token_end": end,
            "char_start": char_start,
            "char_end": char_end,
            "context": normalized[
                matches[context_start].start():
                matches[context_end - 1].end()
            ]
        }

    index = 0

    while index < word_count:

        token = tokens[index]

        # Detect multi-word candidates first
        phrase = tuple(
            tokens[index:index + 2]
        )

        if phrase in CONTEXTUAL_FILLER_PHRASES:

            result["contextual_candidates"].append(
                build_evidence(
                    index,
                    index + 2,
                    "contextual_phrase"
                )
            )

            index += 2
            continue

        # Detect hesitation fillers
        if token in HESITATION_FILLERS:

            result["hesitation_fillers"].append(
                build_evidence(
                    index,
                    index + 1,
                    "hesitation"
                )
            )

        # Detect context-dependent candidates
        elif token in CONTEXTUAL_FILLERS:

            result["contextual_candidates"].append(
                build_evidence(
                    index,
                    index + 1,
                    "contextual_word"
                )
            )

        index += 1

    result["hesitation_filler_count"] = len(
        result["hesitation_fillers"]
    )

    result["contextual_candidate_count"] = len(
        result["contextual_candidates"]
    )

    result["measured_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    return result
def validate_filler_classifications(
    candidates,
    parsed
):

    if not isinstance(parsed, dict):
        raise ValueError("Invalid response object")

    classifications = parsed.get("classifications")

    if not isinstance(classifications, list):
        raise ValueError("Invalid classification format")

    expected = {
        index: candidate
        for index, candidate in enumerate(
            candidates, start=1
        )
    }

    valid_labels = {
        "FILLER",
        "MEANINGFUL",
        "UNCERTAIN"
    }

    seen = set()
    validated = []

    for item in classifications:

        if not isinstance(item, dict):
            raise ValueError("Invalid classification item")

        candidate_id = item.get("candidate_id")

        if type(candidate_id) is not int:
            raise ValueError("Invalid candidate ID")

        if candidate_id not in expected:
            raise ValueError("Unknown candidate ID")

        if candidate_id in seen:
            raise ValueError("Duplicate candidate ID")

        candidate = expected[candidate_id]

        if item.get("text") != candidate["text"]:
            raise ValueError("Candidate text mismatch")

        label = item.get("classification")

        if label not in valid_labels:
            raise ValueError("Invalid classification label")

        explanation = item.get("explanation")

        if (
            not isinstance(explanation, str)
            or not explanation.strip()
        ):
            raise ValueError("Missing explanation")

        validated.append({

            **candidate,

            "candidate_id": candidate_id,

            "classification": label,

            "explanation": explanation

        })

        seen.add(candidate_id)

    if seen != set(expected):
        raise ValueError("Missing candidate classifications")

    return sorted(
        validated,
        key=lambda x: x["token_start"]
    )
def analyze_contextual_fillers(
    transcript,
    groq_client,
    system_prompt,
    model=CONTEXTUAL_MODEL
):

    result = extract_filler_candidates(transcript)

    result.update({

        "model": None,

        "api_used": False,

        "confirmed_contextual_fillers": [],

        "meaningful_candidates": [],

        "uncertain_candidates": [],

        "confirmed_contextual_filler_count": None

    })

    if result["status"] == "INSUFFICIENT_DATA":
        return result

    candidates = result["contextual_candidates"]

    # No ambiguous candidates:
    # complete classification locally.

    if not candidates:

        result.update({

            "status": "PROVISIONAL",

            "confirmed_contextual_filler_count": 0,

            "filler_count":
                result["hesitation_filler_count"],

            "classification_source": "local"

        })

        return result

    payload = {

        "transcript": normalize_transcript(transcript),

        "candidates": [

            {
                **candidate,
                "candidate_id": index
            }

            for index, candidate in enumerate(
                candidates, start=1
            )

        ]

    }

    try:

        result["api_used"] = True
        result["model"] = model

        response = groq_client.chat.completions.create(

            model=model,

            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": json.dumps(payload)
                }
            ],

            temperature=0,

            max_completion_tokens=4096,

            response_format={
                "type": "json_object"
            }
        )

        choice = response.choices[0]

        if choice.finish_reason != "stop":
            raise ValueError("Incomplete AI response")

        parsed = json.loads(
            choice.message.content
        )

        validated = validate_filler_classifications(
            candidates,
            parsed
        )

        result["confirmed_contextual_fillers"] = [

            item for item in validated

            if item["classification"] == "FILLER"

        ]

        result["meaningful_candidates"] = [

            item for item in validated

            if item["classification"] == "MEANINGFUL"

        ]

        result["uncertain_candidates"] = [

            item for item in validated

            if item["classification"] == "UNCERTAIN"

        ]

        result["confirmed_contextual_filler_count"] = len(
            result["confirmed_contextual_fillers"]
        )

        result["classification_source"] = "local+groq"

        if result["uncertain_candidates"]:

            result["status"] = "REQUIRES_REVIEW"

            # Do not finalize incomplete measurements.
            result["filler_count"] = None

        else:

            result["filler_count"] = (

                result["hesitation_filler_count"]

                + result[
                    "confirmed_contextual_filler_count"
                ]

            )

            result["status"] = "PROVISIONAL"

        result["measured_at"] = (
            datetime.now(timezone.utc).isoformat()
        )

    except Exception as e:

        result["status"] = "FAILED"

        result["error_type"] = type(e).__name__

        result["http_status"] = getattr(
            e, "status_code", None
        )

        result["filler_count"] = None

    return result
def extract_filler_clusters(
    filler_result,
    max_gap_words=2
):

    result = {
        "status": "INSUFFICIENT_DATA",
        "filler_count": None,
        "filler_cluster_count": None,
        "clustered_filler_count": None,
        "isolated_filler_count": None,
        "clustered_filler_percentage": None,
        "filler_rate_per_100_words": None,
        "cluster_rate_per_100_words": None,
        "clusters": [],
        "max_gap_words": max_gap_words,
        "measurement_source": "transcript_token_positions"
    }

    if (
        type(max_gap_words) is not int
        or max_gap_words < 0
    ):
        raise ValueError("Invalid maximum word gap")

    if filler_result.get("status") != "PROVISIONAL":

        result["reason"] = (
            "Filler classification is incomplete"
        )

        return result

    word_count = filler_result.get("word_count", 0)

    if word_count < MIN_WORDS:
        return result

    fillers = (

        filler_result.get("hesitation_fillers", [])

        + filler_result.get(
            "confirmed_contextual_fillers", []
        )

    )

    fillers = sorted(
        fillers,
        key=lambda item: item["token_start"]
    )

    filler_count = len(fillers)

    if filler_count != filler_result.get("filler_count"):

        result["status"] = "REQUIRES_REVIEW"

        result["reason"] = (
            "Filler evidence count mismatch"
        )

        return result

    # Validate token positions and prevent overlaps.

    previous_end = 0

    for filler in fillers:

        start = filler["token_start"]
        end = filler["token_end"]

        if (
            type(start) is not int
            or type(end) is not int
            or start < previous_end
            or start < 0
            or end <= start
            or end > word_count
        ):

            result["status"] = "REQUIRES_REVIEW"

            result["reason"] = (
                "Invalid or overlapping filler positions"
            )

            return result

        previous_end = end

    groups = []
    current_group = []

    for filler in fillers:

        if not current_group:

            current_group = [filler]
            continue

        previous = current_group[-1]

        gap_words = (
            filler["token_start"]
            - previous["token_end"]
        )

        if gap_words <= max_gap_words:

            current_group.append(filler)

        else:

            groups.append(current_group)

            current_group = [filler]

    if current_group:

        groups.append(current_group)

    clusters = []

    for group in groups:

        if len(group) < 2:
            continue

        clusters.append({

            "cluster_id": len(clusters) + 1,

            "filler_count": len(group),

            "token_start":
                group[0]["token_start"],

            "token_end":
                group[-1]["token_end"],

            "fillers": [
                item["text"]
                for item in group
            ],

            "evidence": group

        })

    clustered_filler_count = sum(
        cluster["filler_count"]
        for cluster in clusters
    )

    isolated_filler_count = (
        filler_count - clustered_filler_count
    )

    result.update({

        "status": "PROVISIONAL",

        "word_count": word_count,

        "filler_count": filler_count,

        "filler_cluster_count": len(clusters),

        "clustered_filler_count":
            clustered_filler_count,

        "isolated_filler_count":
            isolated_filler_count,

        "clustered_filler_percentage": round(
            clustered_filler_count
            / filler_count * 100,
            2
        ) if filler_count else 0.0,

        "filler_rate_per_100_words": round(
            filler_count / word_count * 100,
            4
        ),

        "cluster_rate_per_100_words": round(
            len(clusters) / word_count * 100,
            4
        ),

        "clusters": clusters,

        "measured_at":
            datetime.now(timezone.utc).isoformat()

    })

    return result
def extract_word_repetition_candidates(transcript):

    normalized = normalize_transcript(transcript)

    matches = list(
        re.finditer(
            r"[a-zA-Z]+(?:'[a-zA-Z]+)?",
            normalized
        )
    )

    tokens = [
        match.group().lower()
        for match in matches
    ]

    word_count = len(tokens)

    result = {
        "status": "PARTIAL",
        "measurement_version": VERSION,
        "word_count": word_count,
        "word_repetition_candidate_count": 0,
        "potential_redundant_words": 0,
        "word_repetition_count": None,
        "word_repetition_candidates": []
    }

    if word_count < MIN_WORDS:

        result["status"] = "INSUFFICIENT_DATA"

        return result

    index = 0

    while index < word_count:

        end = index + 1

        # Identify consecutive identical words.

        while (
            end < word_count
            and tokens[end] == tokens[index]
        ):

            end += 1

        occurrence_count = end - index

        if occurrence_count >= 2:

            token = tokens[index]

            # Exclude known hesitation fillers.
            # Contextual fillers will be reconciled later.

            if token not in HESITATION_FILLERS:

                char_start = matches[index].start()

                char_end = matches[end - 1].end()

                context_start = max(0, index - 6)

                context_end = min(
                    word_count,
                    end + 6
                )

                result[
                    "word_repetition_candidates"
                ].append({

                    "word": token,

                    "text": normalized[
                        char_start:char_end
                    ],

                    "occurrence_count":
                        occurrence_count,

                    "redundant_word_count":
                        occurrence_count - 1,

                    "token_start": index,

                    "token_end": end,

                    "char_start": char_start,

                    "char_end": char_end,

                    "context": normalized[
                        matches[context_start].start():
                        matches[context_end - 1].end()
                    ],

                    "classification": "UNVERIFIED"

                })

        index = end

    candidates = result[
        "word_repetition_candidates"
    ]

    result["word_repetition_candidate_count"] = len(
        candidates
    )

    result["potential_redundant_words"] = sum(

        item["redundant_word_count"]

        for item in candidates

    )

    result["measured_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    return result
def extract_phrase_repetition_candidates(
    transcript,
    min_phrase_length=2,
    max_phrase_length=6
):

    if (
        type(min_phrase_length) is not int
        or type(max_phrase_length) is not int
        or min_phrase_length < 2
        or max_phrase_length < min_phrase_length
    ):
        raise ValueError("Invalid phrase length configuration")

    normalized = normalize_transcript(transcript)

    matches = list(
        re.finditer(
            r"[a-zA-Z]+(?:'[a-zA-Z]+)?",
            normalized
        )
    )

    tokens = [
        match.group().lower()
        for match in matches
    ]

    word_count = len(tokens)

    result = {
        "status": "PARTIAL",
        "measurement_version": VERSION,
        "word_count": word_count,
        "phrase_repetition_candidate_count": 0,
        "potential_redundant_phrases": 0,
        "potential_redundant_phrase_words": 0,
        "phrase_repetition_count": None,
        "phrase_repetition_candidates": []
    }

    if word_count < MIN_WORDS:

        result["status"] = "INSUFFICIENT_DATA"

        return result

    index = 0

    while index < word_count:

        best_candidate = None

        for length in range(
            min_phrase_length,
            max_phrase_length + 1
        ):

            if index + (2 * length) > word_count:
                continue

            phrase = tokens[index:index + length]

            # Exclude phrases containing only
            # repeated copies of a single word.

            if len(set(phrase)) == 1:
                continue

            # Exclude phrases made entirely
            # of known hesitation fillers.

            if all(
                token in HESITATION_FILLERS
                for token in phrase
            ):
                continue

            # Exclude larger phrases constructed
            # from a smaller repeating sequence.

            is_composite = any(

                length % unit == 0

                and phrase == (
                    phrase[:unit] * (length // unit)
                )

                for unit in range(1, length)

            )

            if is_composite:
                continue

            occurrence_count = 1

            end = index + length

            # Identify consecutive copies.

            while (
                end + length <= word_count
                and tokens[end:end + length] == phrase
            ):

                occurrence_count += 1

                end += length

            if occurrence_count < 2:
                continue

            redundant_phrase_count = (
                occurrence_count - 1
            )

            redundant_word_count = (
                redundant_phrase_count * length
            )

            candidate = {

                "phrase": " ".join(phrase),

                "phrase_length": length,

                "occurrence_count": occurrence_count,

                "redundant_phrase_count":
                    redundant_phrase_count,

                "redundant_word_count":
                    redundant_word_count,

                "token_start": index,

                "token_end": end

            }

            # Prefer the candidate covering the
            # greatest number of redundant words.

            if (
                best_candidate is None

                or (
                    redundant_word_count
                    >
                    best_candidate["redundant_word_count"]
                )
            ):

                best_candidate = candidate

        if best_candidate is None:

            index += 1

            continue

        start = best_candidate["token_start"]

        end = best_candidate["token_end"]

        char_start = matches[start].start()

        char_end = matches[end - 1].end()

        context_start = max(0, start - 6)

        context_end = min(word_count, end + 6)

        best_candidate.update({

            "text": normalized[char_start:char_end],

            "char_start": char_start,

            "char_end": char_end,

            "context": normalized[
                matches[context_start].start():
                matches[context_end - 1].end()
            ],

            "classification": "UNVERIFIED"

        })

        result[
            "phrase_repetition_candidates"
        ].append(best_candidate)

        # Prevent overlapping phrase candidates.

        index = end

    candidates = result[
        "phrase_repetition_candidates"
    ]

    result["phrase_repetition_candidate_count"] = len(
        candidates
    )

    result["potential_redundant_phrases"] = sum(

        item["redundant_phrase_count"]

        for item in candidates

    )

    result["potential_redundant_phrase_words"] = sum(

        item["redundant_word_count"]

        for item in candidates

    )

    result["measured_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    return result
def extract_repetition_metrics(
    transcript,
    filler_result=None
):

    word_result = (
        extract_word_repetition_candidates(
            transcript
        )
    )

    phrase_result = (
        extract_phrase_repetition_candidates(
            transcript
        )
    )

    word_count = word_result["word_count"]

    result = {
        "status": "PARTIAL",
        "measurement_version": VERSION,
        "word_count": word_count,

        "raw_word_candidate_count": 0,
        "raw_phrase_candidate_count": 0,

        "word_repetition_candidate_count": 0,
        "phrase_repetition_candidate_count": 0,

        "potential_redundant_words": 0,
        "potential_redundant_phrases": 0,

        "word_repetition_count": None,
        "phrase_repetition_count": None,

        "word_repetition_candidates": [],
        "phrase_repetition_candidates": [],

        "excluded_candidates": [],

        "filler_reconciliation_status": "PENDING"
    }

    if word_count < MIN_WORDS:

        result["status"] = "INSUFFICIENT_DATA"

        return result

    word_candidates = word_result[
        "word_repetition_candidates"
    ]

    phrase_candidates = phrase_result[
        "phrase_repetition_candidates"
    ]

    result["raw_word_candidate_count"] = len(
        word_candidates
    )

    result["raw_phrase_candidate_count"] = len(
        phrase_candidates
    )

    def overlaps(first, second):

        return (

            first["token_start"]
            < second["token_end"]

            and

            second["token_start"]
            < first["token_end"]

        )

    filler_spans = []

    # Reconcile only completed filler measurements.

    if filler_result is not None:

        if (
            filler_result.get("status") == "PROVISIONAL"

            and filler_result.get("word_count") == word_count

            and filler_result.get("filler_count") is not None
        ):

            filler_spans = (

                filler_result.get(
                    "hesitation_fillers", []
                )

                + filler_result.get(
                    "confirmed_contextual_fillers", []
                )

            )

            if len(filler_spans) != filler_result["filler_count"]:

                result["status"] = "REQUIRES_REVIEW"

                result["reason"] = (
                    "Filler evidence count mismatch"
                )

                return result

            normalized = normalize_transcript(transcript)

            matches = list(
                re.finditer(
                    r"[a-zA-Z]+(?:'[a-zA-Z]+)?",
                    normalized
                )
            )

            for filler in filler_spans:

                start = filler["token_start"]

                end = filler["token_end"]

                if (
                    type(start) is not int
                    or type(end) is not int
                    or start < 0
                    or end <= start
                    or end > word_count
                ):

                    result["status"] = "REQUIRES_REVIEW"

                    result["reason"] = (
                        "Invalid filler evidence positions"
                    )

                    return result

                actual_text = normalized[
                    matches[start].start():
                    matches[end - 1].end()
                ]

                if actual_text != filler["text"]:

                    result["status"] = "REQUIRES_REVIEW"

                    result["reason"] = (
                        "Filler evidence text mismatch"
                    )

                    return result

            result["filler_reconciliation_status"] = (
                "COMPLETED"
            )

        else:

            result["filler_reconciliation_status"] = (
                "INCOMPLETE"
            )

    def covered_by_fillers(candidate):

        covered_tokens = set()

        for filler in filler_spans:

            covered_tokens.update(
                range(
                    filler["token_start"],
                    filler["token_end"]
                )
            )

        candidate_tokens = set(
            range(
                candidate["token_start"],
                candidate["token_end"]
            )
        )

        return candidate_tokens.issubset(
            covered_tokens
        )

    retained_phrases = []

    # First reconcile phrase candidates.

    for candidate in phrase_candidates:

        if covered_by_fillers(candidate):

            result["excluded_candidates"].append({

                **candidate,

                "candidate_type": "PHRASE",

                "exclusion_reason":
                    "ALREADY_ASSESSED_AS_FILLER"

            })

            continue

        # Partial filler overlap requires review.

        candidate = {

            **candidate,

            "candidate_type": "PHRASE",

            "partial_filler_overlap": any(

                overlaps(candidate, filler)

                for filler in filler_spans

            )

        }

        retained_phrases.append(candidate)

    retained_words = []

    # Reconcile individual word candidates.

    for candidate in word_candidates:

        if covered_by_fillers(candidate):

            result["excluded_candidates"].append({

                **candidate,

                "candidate_type": "WORD",

                "exclusion_reason":
                    "ALREADY_ASSESSED_AS_FILLER"

            })

            continue

        overlapping_phrases = [

            phrase

            for phrase in retained_phrases

            if overlaps(candidate, phrase)

        ]

        if overlapping_phrases:

            result["excluded_candidates"].append({

                **candidate,

                "candidate_type": "WORD",

                "exclusion_reason":
                    "OVERLAPPING_PHRASE_CANDIDATE",

                "overlapping_phrase_spans": [

                    {
                        "token_start": phrase["token_start"],
                        "token_end": phrase["token_end"]
                    }

                    for phrase in overlapping_phrases

                ]

            })

            continue

        retained_words.append({

            **candidate,

            "candidate_type": "WORD",

            "partial_filler_overlap": any(

                overlaps(candidate, filler)

                for filler in filler_spans

            )

        })

    result.update({

        "word_repetition_candidates":
            retained_words,

        "phrase_repetition_candidates":
            retained_phrases,

        "word_repetition_candidate_count":
            len(retained_words),

        "phrase_repetition_candidate_count":
            len(retained_phrases),

        "potential_redundant_words": sum(

            item["redundant_word_count"]

            for item in retained_words

        ),

        "potential_redundant_phrases": sum(

            item["redundant_phrase_count"]

            for item in retained_phrases

        ),

        "measured_at":
            datetime.now(timezone.utc).isoformat()

    })

    return result
def validate_repetition_classifications(
    candidates,
    parsed
):

    allowed_labels = {
        "UNNECESSARY",
        "MEANINGFUL",
        "UNCERTAIN"
    }

    if not isinstance(parsed, dict):

        raise ValueError(
            "Invalid response object"
        )

    classifications = parsed.get(
        "classifications"
    )

    if not isinstance(classifications, list):

        raise ValueError(
            "Missing or invalid classifications"
        )

    expected_candidates = {

        index: candidate

        for index, candidate in enumerate(
            candidates,
            start=1
        )

    }

    validated = []

    seen_ids = set()

    for item in classifications:

        if not isinstance(item, dict):

            raise ValueError(
                "Invalid classification item"
            )

        candidate_id = item.get(
            "candidate_id"
        )

        if type(candidate_id) is not int:

            raise ValueError(
                "Invalid candidate ID type"
            )

        if candidate_id not in expected_candidates:

            raise ValueError(
                f"Unknown candidate ID: {candidate_id}"
            )

        if candidate_id in seen_ids:

            raise ValueError(
                f"Duplicate candidate ID: {candidate_id}"
            )

        original = expected_candidates[
            candidate_id
        ]

        if item.get("text") != original["text"]:

            raise ValueError(
                f"Evidence text mismatch: {candidate_id}"
            )

        classification = item.get(
            "classification"
        )

        if (
            not isinstance(classification, str)
            or classification not in allowed_labels
        ):

            raise ValueError(
                f"Invalid classification: {classification}"
            )

        explanation = item.get(
            "explanation"
        )

        if (
            not isinstance(explanation, str)
            or not explanation.strip()
        ):

            raise ValueError(
                f"Missing explanation: {candidate_id}"
            )

        # Unresolved filler overlap cannot
        # receive a final repetition classification.

        if (
            original.get("partial_filler_overlap", False)

            and classification != "UNCERTAIN"
        ):

            raise ValueError(
                f"Unresolved filler overlap: {candidate_id}"
            )

        validated.append({

            **original,

            "candidate_id": candidate_id,

            "classification": classification,

            "explanation": explanation.strip()

        })

        seen_ids.add(candidate_id)

    missing_ids = (

        set(expected_candidates)

        - seen_ids

    )

    if missing_ids:

        raise ValueError(
            f"Missing candidate IDs: {sorted(missing_ids)}"
        )

    return sorted(

        validated,

        key=lambda item: item["token_start"]

    )
def analyze_contextual_repetitions(
    transcript,
    groq_client,
    system_prompt,
    filler_result=None,
    model=CONTEXTUAL_MODEL
):

    measurement = extract_repetition_metrics(
        transcript=transcript,
        filler_result=filler_result
    )

    result = {

        **measurement,

        "model": None,

        "api_used": False,

        "classification_source": None,

        "validated_classifications": [],

        "unnecessary_candidates": [],

        "meaningful_candidates": [],

        "uncertain_candidates": [],

        "provisional_word_repetition_count": None,

        "provisional_phrase_repetition_count": None,

        "review_reasons": []

    }

    if measurement["status"] != "PARTIAL":

        return result

    candidates = sorted(

        measurement["word_repetition_candidates"]

        + measurement["phrase_repetition_candidates"],

        key=lambda item: item["token_start"]

    )

    # Identify unresolved evidence.

    if (
        measurement["filler_reconciliation_status"]
        != "COMPLETED"
    ):

        result["review_reasons"].append(
            "FILLER_RECONCILIATION_INCOMPLETE"
        )

    overlapping_candidates = [

        item

        for item in measurement["excluded_candidates"]

        if item["exclusion_reason"]
        == "OVERLAPPING_PHRASE_CANDIDATE"

    ]

    if overlapping_candidates:

        result["review_reasons"].append(
            "OVERLAPPING_EVIDENCE_REQUIRES_REVIEW"
        )

    if any(

        item.get("partial_filler_overlap", False)

        for item in candidates

    ):

        result["review_reasons"].append(
            "PARTIAL_FILLER_OVERLAP"
        )

    try:

        # Avoid unnecessary API requests.

        if not candidates:

            validated = []

            result["classification_source"] = "local"

        else:

            payload = {

                "transcript":
                    normalize_transcript(transcript),

                "candidates": [

                    {

                        **candidate,

                        "candidate_id": index

                    }

                    for index, candidate in enumerate(
                        candidates,
                        start=1
                    )

                ]

            }

            result["api_used"] = True

            result["model"] = model

            response = groq_client.chat.completions.create(

                model=model,

                messages=[

                    {
                        "role": "system",
                        "content": system_prompt
                    },

                    {
                        "role": "user",
                        "content": json.dumps(
                            payload,
                            ensure_ascii=False
                        )
                    }

                ],

                temperature=0,

                max_completion_tokens=4096,

                response_format={
                    "type": "json_object"
                }

            )

            choice = response.choices[0]

            if choice.finish_reason != "stop":

                raise ValueError(
                    f"Incomplete response: "
                    f"{choice.finish_reason}"
                )

            parsed = json.loads(
                choice.message.content
            )

            validated = (
                validate_repetition_classifications(
                    candidates=candidates,
                    parsed=parsed
                )
            )

            result["classification_source"] = (
                "local+groq"
            )

        unnecessary = [

            item for item in validated

            if item["classification"] == "UNNECESSARY"

        ]

        meaningful = [

            item for item in validated

            if item["classification"] == "MEANINGFUL"

        ]

        uncertain = [

            item for item in validated

            if item["classification"] == "UNCERTAIN"

        ]

        result.update({

            "validated_classifications": validated,

            "unnecessary_candidates": unnecessary,

            "meaningful_candidates": meaningful,

            "uncertain_candidates": uncertain

        })

        if uncertain:

            result["review_reasons"].append(
                "UNCERTAIN_CLASSIFICATIONS"
            )

        word_repetitions = sum(

            item["redundant_word_count"]

            for item in unnecessary

            if item["candidate_type"] == "WORD"

        )

        phrase_repetitions = sum(

            item["redundant_phrase_count"]

            for item in unnecessary

            if item["candidate_type"] == "PHRASE"

        )

        if not uncertain:

            result[
                "provisional_word_repetition_count"
            ] = word_repetitions

            result[
                "provisional_phrase_repetition_count"
            ] = phrase_repetitions

        # Do not release final counts while
        # unresolved evidence remains.

        if result["review_reasons"]:

            result["status"] = "REQUIRES_REVIEW"

        else:

            result["status"] = "PROVISIONAL"

            result["word_repetition_count"] = (
                word_repetitions
            )

            result["phrase_repetition_count"] = (
                phrase_repetitions
            )

    except Exception as error:

        result["status"] = "FAILED"

        result["error_type"] = type(error).__name__

        result["http_status"] = getattr(
            error,
            "status_code",
            None
        )

        result["word_repetition_count"] = None

        result["phrase_repetition_count"] = None

    result["measured_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    return result
def get_redundant_token_positions(candidate):

    candidate_type = candidate.get(
        "candidate_type"
    )

    start = candidate.get("token_start")

    end = candidate.get("token_end")

    occurrences = candidate.get(
        "occurrence_count"
    )

    if (
        type(start) is not int
        or type(end) is not int
        or type(occurrences) is not int
        or start < 0
        or end <= start
        or occurrences < 2
    ):

        raise ValueError(
            "Invalid repetition candidate evidence"
        )

    if candidate_type == "WORD":

        if end - start != occurrences:

            raise ValueError(
                "Invalid word repetition span"
            )

        if candidate.get(
            "redundant_word_count"
        ) != occurrences - 1:

            raise ValueError(
                "Invalid redundant word count"
            )

        return list(
            range(start + 1, end)
        )

    elif candidate_type == "PHRASE":

        phrase_length = candidate.get(
            "phrase_length"
        )

        if (
            type(phrase_length) is not int
            or phrase_length < 2
        ):

            raise ValueError(
                "Invalid phrase length"
            )

        if (
            end - start
            != phrase_length * occurrences
        ):

            raise ValueError(
                "Invalid phrase repetition span"
            )

        if candidate.get(
            "redundant_phrase_count"
        ) != occurrences - 1:

            raise ValueError(
                "Invalid redundant phrase count"
            )

        return list(

            range(
                start + phrase_length,
                end
            )

        )

    else:

        raise ValueError(
            f"Unsupported candidate type: "
            f"{candidate_type}"
        )
def resolve_repetition_overlaps(
    classified_candidates,
    word_count
):

    result = {
        "status": "REQUIRES_REVIEW",
        "word_repetition_count": None,
        "phrase_repetition_count": None,
        "counted_word_positions": [],
        "counted_phrase_positions": [],
        "excluded_duplicate_word_positions": [],
        "counted_phrase_evidence": [],
        "review_reasons": []
    }

    if type(word_count) is not int or word_count < 30:

        result["status"] = "INSUFFICIENT_DATA"

        return result

    allowed_labels = {
        "UNNECESSARY",
        "MEANINGFUL",
        "UNCERTAIN"
    }

    for candidate in classified_candidates:

        if candidate.get("classification") not in allowed_labels:

            result["review_reasons"].append(
                "INVALID_CLASSIFICATION"
            )

        if candidate.get("classification") == "UNCERTAIN":

            result["review_reasons"].append(
                "UNCERTAIN_CLASSIFICATIONS"
            )

        if candidate.get("partial_filler_overlap", False):

            result["review_reasons"].append(
                "PARTIAL_FILLER_OVERLAP"
            )

    if result["review_reasons"]:

        result["review_reasons"] = sorted(
            set(result["review_reasons"])
        )

        return result

    unnecessary = [

        candidate

        for candidate in classified_candidates

        if candidate["classification"] == "UNNECESSARY"

    ]

    phrase_candidates = [

        candidate

        for candidate in unnecessary

        if candidate["candidate_type"] == "PHRASE"

    ]

    word_candidates = [

        candidate

        for candidate in unnecessary

        if candidate["candidate_type"] == "WORD"

    ]

    phrase_positions = set()

    word_positions = set()

    duplicate_word_positions = set()

    phrase_count = 0

    phrase_evidence = []

    try:

        # Validate all candidate positions.

        for candidate in classified_candidates:

            positions = get_redundant_token_positions(
                candidate
            )

            if candidate["token_end"] > word_count:

                raise ValueError(
                    "Candidate exceeds transcript bounds"
                )

        # Process confirmed unnecessary phrases first.

        for candidate in phrase_candidates:

            positions = set(
                get_redundant_token_positions(
                    candidate
                )
            )

            if positions & phrase_positions:

                result["review_reasons"].append(
                    "OVERLAPPING_REDUNDANT_PHRASES"
                )

                return result

            phrase_positions.update(positions)

            phrase_count += candidate[
                "redundant_phrase_count"
            ]

            phrase_evidence.append(candidate)

        # Count only independent redundant words.

        for candidate in word_candidates:

            positions = set(
                get_redundant_token_positions(
                    candidate
                )
            )

            duplicate_word_positions.update(
                positions & phrase_positions
            )

            word_positions.update(
                positions - phrase_positions
            )

        assert not (
            word_positions & phrase_positions
        )

        result.update({

            "status": "PROVISIONAL",

            "word_repetition_count":
                len(word_positions),

            "phrase_repetition_count":
                phrase_count,

            "counted_word_positions":
                sorted(word_positions),

            "counted_phrase_positions":
                sorted(phrase_positions),

            "excluded_duplicate_word_positions":
                sorted(duplicate_word_positions),

            "counted_phrase_evidence":
                phrase_evidence

        })

    except (ValueError, KeyError, TypeError, AssertionError):

        result["status"] = "REQUIRES_REVIEW"

        result["review_reasons"].append(
            "INVALID_REPETITION_EVIDENCE"
        )

    return result
def prepare_repetition_candidates(
    measurement,
    filler_result
):

    if measurement["status"] != "PARTIAL":

        raise ValueError(
            "Repetition measurement is not eligible"
        )

    if (
        measurement["filler_reconciliation_status"]
        != "COMPLETED"
    ):

        raise ValueError(
            "Filler reconciliation is incomplete"
        )

    filler_evidence = (

        filler_result["hesitation_fillers"]

        + filler_result[
            "confirmed_contextual_fillers"
        ]

    )

    filler_positions = set()

    for filler in filler_evidence:

        filler_positions.update(

            range(
                filler["token_start"],
                filler["token_end"]
            )

        )

    retained_candidates = (

        measurement["word_repetition_candidates"]

        + measurement["phrase_repetition_candidates"]

    )

    recovered_candidates = [

        candidate

        for candidate in measurement[
            "excluded_candidates"
        ]

        if candidate["exclusion_reason"]
        == "OVERLAPPING_PHRASE_CANDIDATE"

    ]

    prepared_candidates = []

    for candidate in (
        retained_candidates + recovered_candidates
    ):

        candidate = dict(candidate)

        candidate_positions = set(

            range(
                candidate["token_start"],
                candidate["token_end"]
            )

        )

        if candidate_positions <= filler_positions:

            continue

        candidate["partial_filler_overlap"] = bool(

            candidate_positions & filler_positions

        )

        candidate["recovered_from_overlap"] = (

            candidate.get("exclusion_reason")

            == "OVERLAPPING_PHRASE_CANDIDATE"

        )

        candidate.pop("exclusion_reason", None)

        candidate.pop("overlapping_phrase_spans", None)

        prepared_candidates.append(candidate)

    prepared_candidates.sort(

        key=lambda item: (

            item["token_start"],

            item["token_end"],

            item["candidate_type"]

        )

    )

    return prepared_candidates
def analyze_contextual_repetitions_v2(
    transcript,
    groq_client,
    system_prompt,
    filler_result=None,
    model=CONTEXTUAL_MODEL
):

    measurement = extract_repetition_metrics(

        transcript=transcript,

        filler_result=filler_result

    )

    result = {

        **measurement,

        "model": None,

        "api_used": False,

        "classification_source": None,

        "prepared_candidates": [],

        "recovered_candidate_count": 0,

        "validated_classifications": [],

        "unnecessary_candidates": [],

        "meaningful_candidates": [],

        "uncertain_candidates": [],

        "overlap_resolution": None,

        "review_reasons": []

    }

    if measurement["status"] != "PARTIAL":

        return result

    if (
        measurement["filler_reconciliation_status"]
        != "COMPLETED"
    ):

        result["status"] = "REQUIRES_REVIEW"

        result["review_reasons"].append(
            "FILLER_RECONCILIATION_INCOMPLETE"
        )

        return result

    try:

        candidates = prepare_repetition_candidates(

            measurement=measurement,

            filler_result=filler_result

        )

        result["prepared_candidates"] = candidates

        result["recovered_candidate_count"] = sum(

            int(
                candidate["recovered_from_overlap"]
            )

            for candidate in candidates

        )

        # Protect unresolved filler overlap.

        if any(

            candidate["partial_filler_overlap"]

            for candidate in candidates

        ):

            result["status"] = "REQUIRES_REVIEW"

            result["review_reasons"].append(
                "PARTIAL_FILLER_OVERLAP"
            )

            return result

        # Skip the API if no candidates exist.

        if not candidates:

            validated = []

            result["classification_source"] = "local"

        else:

            payload = {

                "transcript":
                    normalize_transcript(transcript),

                "candidates": [

                    {

                        **candidate,

                        "candidate_id": index

                    }

                    for index, candidate in enumerate(

                        candidates,

                        start=1

                    )

                ]

            }

            result["api_used"] = True

            result["model"] = model

            response = groq_client.chat.completions.create(

                model=model,

                messages=[

                    {
                        "role": "system",
                        "content": system_prompt
                    },

                    {
                        "role": "user",
                        "content": json.dumps(
                            payload,
                            ensure_ascii=False
                        )
                    }

                ],

                temperature=0,

                max_completion_tokens=4096,

                response_format={
                    "type": "json_object"
                }

            )

            choice = response.choices[0]

            if choice.finish_reason != "stop":

                raise ValueError(
                    "Incomplete contextual response"
                )

            parsed = json.loads(
                choice.message.content
            )

            validated = (
                validate_repetition_classifications(

                    candidates=candidates,

                    parsed=parsed

                )
            )

            result["classification_source"] = (
                "local+groq"
            )

        result["validated_classifications"] = validated

        result["unnecessary_candidates"] = [

            candidate

            for candidate in validated

            if candidate["classification"]
            == "UNNECESSARY"

        ]

        result["meaningful_candidates"] = [

            candidate

            for candidate in validated

            if candidate["classification"]
            == "MEANINGFUL"

        ]

        result["uncertain_candidates"] = [

            candidate

            for candidate in validated

            if candidate["classification"]
            == "UNCERTAIN"

        ]

        # Resolve duplicate repetition penalties.

        resolution = resolve_repetition_overlaps(

            classified_candidates=validated,

            word_count=measurement["word_count"]

        )

        result["overlap_resolution"] = resolution

        result["status"] = resolution["status"]

        result["review_reasons"] = resolution[
            "review_reasons"
        ]

        result["word_repetition_count"] = resolution[
            "word_repetition_count"
        ]

        result["phrase_repetition_count"] = resolution[
            "phrase_repetition_count"
        ]

    except Exception as error:

        result["status"] = "FAILED"

        result["error_type"] = type(error).__name__

        result["http_status"] = getattr(

            error,

            "status_code",

            None

        )

        result["word_repetition_count"] = None

        result["phrase_repetition_count"] = None

    result["measured_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    return result

def _whole_excerpt(transcript, excerpt):
    return bool(re.search(r"(?<![\w'])" + re.escape(excerpt) + r"(?![\w'])", transcript))


def _edit_signature(transcript, finding, replacement_key):
    from difflib import SequenceMatcher
    original = finding["original_text"]
    matches = list(re.finditer(r"(?<![\w'])" + re.escape(original) + r"(?![\w'])", transcript))
    if len(matches) != 1:
        return None
    base = len(tokenize_transcript(transcript[:matches[0].start()]))
    before = tokenize_transcript(original)
    after = tokenize_transcript(finding[replacement_key])
    return tuple((base+i, base+j, tuple(after[k:l]))
                 for tag,i,j,k,l in SequenceMatcher(None,before,after,autojunk=False).get_opcodes()
                 if tag != "equal")


def reconcile_linguistic_findings(transcript, grammar, vocabulary):
    """Remove only demonstrably identical lexical edits at unique locations."""
    transcript = normalize_transcript(transcript)
    seen = set()
    for item in grammar["evidence"]:
        signature = _edit_signature(transcript, item, "corrected_text")
        if signature:
            seen.add(signature)
    retained, excluded = [], []
    for item in vocabulary["evidence"]:
        signature = _edit_signature(transcript, item, "suggested_text")
        if signature and signature in seen:
            excluded.append({**item, "exclusion_reason": "DUPLICATE_GRAMMAR_EDIT"})
        else:
            retained.append(item)
    return retained, excluded
