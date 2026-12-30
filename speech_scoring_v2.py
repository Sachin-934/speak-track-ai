"""
SpeakTrack AI - Unified Communication Scoring Engine V2

Independent audio and transcript-based assessment.
"""

import math
import re

from datetime import datetime, timezone

VERSION = "audio+transcript-v2"

SCORING_WEIGHTS = {
    "grammar": 30,
    "vocabulary": 20,
    "fluency": 20,
    "filler_words": 15,
    "repetition": 15
}

MIN_WORDS = 30
MIN_DURATION_SECONDS = 20.0


def clamp(value, minimum=0.0, maximum=1.0):
    return max(minimum, min(maximum, value))


def get_performance_level(score):

    if score is None:
        return "Insufficient Data"

    if score >= 85:
        return "Excellent"

    if score >= 70:
        return "Good"

    if score >= 55:
        return "Average"

    if score >= 40:
        return "Needs Improvement"

    return "Beginner"


def validate_recording(word_count, duration):

    if word_count < MIN_WORDS:
        return False, "Insufficient spoken words"

    if duration < MIN_DURATION_SECONDS:
        return False, "Recording duration is too short"

    return True, None


def calculate_overall_score(scores):

    validated_scores = {}

    for category, maximum in SCORING_WEIGHTS.items():

        value = scores.get(category)

        if value is None:
            return None

        value = float(value)

        if not math.isfinite(value):
            raise ValueError(
                f"Invalid score for {category}"
            )

        if not 0 <= value <= maximum:
            raise ValueError(
                f"{category} must be between 0 and {maximum}"
            )

        validated_scores[category] = value

    return round(sum(validated_scores.values()), 1)
def score_grammar(
    word_count,
    grammar_errors,
    structure_errors,
    tense_errors,
    sentence_count
):
    """
    Calculate evidence-based grammar score out of 30.

    Error categories must be mutually exclusive.
    """

    if word_count < MIN_WORDS or sentence_count <= 0:
        return {
            "score": None,
            "maximum_score": 30,
            "status": "INSUFFICIENT_DATA"
        }

    if min(grammar_errors, structure_errors, tense_errors) < 0:
        raise ValueError("Error counts cannot be negative")

    # Normalize errors per 100 words
    grammar_rate = grammar_errors / word_count * 100
    structure_rate = structure_errors / word_count * 100
    tense_rate = tense_errors / word_count * 100

    # Grammatical accuracy - 12 marks
    accuracy_score = 12 * math.exp(
        -0.18 * grammar_rate
    )

    # Sentence construction - 10 marks
    structure_score = 10 * math.exp(
        -0.25 * structure_rate
    )

    # Tense and contextual correctness - 8 marks
    tense_score = 8 * math.exp(
        -0.30 * tense_rate
    )

    components = {
        "grammatical_accuracy": round(accuracy_score, 2),
        "sentence_construction": round(structure_score, 2),
        "tense_correctness": round(tense_score, 2)
    }

    total_score = round(sum(components.values()), 1)

    return {
        "score": total_score,
        "maximum_score": 30,
        "status": "PROVISIONAL",
        "components": components,
        "metrics": {
            "word_count": word_count,
            "sentence_count": sentence_count,
            "grammar_errors": grammar_errors,
            "structure_errors": structure_errors,
            "tense_errors": tense_errors,
            "grammar_errors_per_100_words": round(
                grammar_rate, 2
            ),
            "structure_errors_per_100_words": round(
                structure_rate, 2
            ),
            "tense_errors_per_100_words": round(
                tense_rate, 2
            )
        }
    }
#+===========================================================
#vocabulary scoring function
#============================================================
def tokenize_transcript(transcript):

    return re.findall(
        r"[a-zA-Z]+(?:'[a-zA-Z]+)?",
        (transcript or "").lower()
    )


def calculate_mattr(tokens, window_size=30):

    if len(tokens) < window_size:
        return None

    ratios = []

    for i in range(len(tokens) - window_size + 1):

        window = tokens[i:i + window_size]

        ratio = len(set(window)) / window_size

        ratios.append(ratio)

    return sum(ratios) / len(ratios)


def score_vocabulary(
    transcript,
    inappropriate_word_count,
    vocabulary_range_ratio
):
    """
    Calculate provisional vocabulary score out of 20.

    vocabulary_range_ratio:
        Independently assessed vocabulary range (0 to 1).

    inappropriate_word_count:
        Contextually incorrect word usage count.
    """

    tokens = tokenize_transcript(transcript)

    word_count = len(tokens)

    if (
        word_count < MIN_WORDS
        or inappropriate_word_count is None
        or vocabulary_range_ratio is None
    ):
        return {
            "score": None,
            "maximum_score": 20,
            "status": "INSUFFICIENT_DATA"
        }

    if not 0 <= vocabulary_range_ratio <= 1:
        raise ValueError("Range ratio must be between 0 and 1")

    if not 0 <= inappropriate_word_count <= word_count:
        raise ValueError("Invalid inappropriate word count")

    unique_words = len(set(tokens))

    mattr = calculate_mattr(tokens)

    inappropriate_rate = (
        inappropriate_word_count / word_count * 100
    )

    # Vocabulary diversity - 6 marks
    diversity_score = 6 * clamp(
        (mattr - 0.35) / 0.55
    )

    # Word appropriateness - 8 marks
    appropriateness_score = 8 * math.exp(
        -0.20 * inappropriate_rate
    )

    # Vocabulary range - 6 marks
    range_score = 6 * vocabulary_range_ratio

    components = {
        "vocabulary_diversity": round(diversity_score, 2),
        "word_appropriateness": round(appropriateness_score, 2),
        "vocabulary_range": round(range_score, 2)
    }

    return {
        "score": round(sum(components.values()), 1),
        "maximum_score": 20,
        "status": "PROVISIONAL",
        "components": components,
        "metrics": {
            "word_count": word_count,
            "unique_words": unique_words,
            "mattr": round(mattr, 3),
            "inappropriate_word_count": inappropriate_word_count,
            "inappropriate_words_per_100": round(
                inappropriate_rate, 2
            ),
            "vocabulary_range_ratio": vocabulary_range_ratio
        }
    }
# ==========================================
# FLUENCY SCORING ENGINE
# ==========================================

def score_fluency(
    word_count,
    duration_seconds,
    words_per_minute,
    medium_pauses_per_minute,
    long_pauses_per_minute,
    speech_ratio,
    pace_variation,
    audio_reliable
):
    """
    Calculate provisional fluency score out of 20.

    speech_ratio:
        Voiced duration / speaking span (0 to 1).

    pace_variation:
        Coefficient of variation of speaking pace
        across time windows.

    audio_reliable:
        Whether audio measurements are reliable.
    """

    eligible, reason = validate_recording(
        word_count,
        duration_seconds
    )

    required_metrics = [
        words_per_minute,
        medium_pauses_per_minute,
        long_pauses_per_minute,
        speech_ratio,
        pace_variation
    ]

    if (
        not eligible
        or not audio_reliable
        or any(v is None for v in required_metrics)
    ):
        return {
            "score": None,
            "maximum_score": 20,
            "status": "INSUFFICIENT_DATA",
            "reason": reason or "Missing or unreliable measurements"
        }

    if any(
        not math.isfinite(v) or v < 0
        for v in required_metrics
    ):
        raise ValueError("Invalid fluency measurements")

    if not 0 <= speech_ratio <= 1:
        raise ValueError("Speech ratio must be between 0 and 1")

    # 1. Speaking pace - 5 marks

    if 110 <= words_per_minute <= 160:
        pace_score = 5.0

    elif words_per_minute < 110:
        pace_score = 5 * clamp(
            (words_per_minute - 60) / 50
        )

    else:
        pace_score = 5 * clamp(
            (230 - words_per_minute) / 70
        )

    # 2. Pause management - 6 marks

    pause_load = (
        0.5 * medium_pauses_per_minute
        + 1.5 * long_pauses_per_minute
    )

    pause_score = 6 * math.exp(
        -0.35 * pause_load
    )

    # 3. Speech continuity - 5 marks

    continuity_score = 5 * clamp(
        (speech_ratio - 0.30) / 0.50
    )

    # 4. Pace consistency - 4 marks

    consistency_score = 4 * clamp(
        (0.60 - pace_variation) / 0.50
    )

    components = {
        "speaking_pace": round(pace_score, 2),
        "pause_management": round(pause_score, 2),
        "speech_continuity": round(continuity_score, 2),
        "pace_consistency": round(consistency_score, 2)
    }

    return {
        "score": round(sum(components.values()), 1),
        "maximum_score": 20,
        "status": "PROVISIONAL",
        "components": components,
        "metrics": {
            "word_count": word_count,
            "duration_seconds": duration_seconds,
            "words_per_minute": words_per_minute,
            "medium_pauses_per_minute": medium_pauses_per_minute,
            "long_pauses_per_minute": long_pauses_per_minute,
            "speech_ratio": speech_ratio,
            "pace_variation": pace_variation,
            "audio_reliable": audio_reliable
        }
    }

# ==========================================
# FILLER WORD SCORING ENGINE
# ==========================================

def score_fillers(
    word_count,
    filler_count,
    filler_cluster_count
):
    """
    Calculate provisional filler score out of 15.

    filler_count:
        Confirmed filler occurrences.

    filler_cluster_count:
        Number of distinct groups of consecutive fillers.
    """

    if (
        word_count < MIN_WORDS
        or filler_count is None
        or filler_cluster_count is None
    ):
        return {
            "score": None,
            "maximum_score": 15,
            "status": "INSUFFICIENT_DATA"
        }

    if not 0 <= filler_count <= word_count:
        raise ValueError("Invalid filler count")

    if not 0 <= filler_cluster_count <= filler_count // 2:
        raise ValueError("Invalid filler cluster count")

    # Normalize per 100 spoken words

    filler_rate = filler_count / word_count * 100

    cluster_rate = (
        filler_cluster_count / word_count * 100
    )

    # 1. Filler frequency - 10 marks

    frequency_score = 10 * math.exp(
        -0.25 * filler_rate
    )

    # 2. Filler usage patterns - 5 marks

    pattern_score = 5 * math.exp(
        -0.60 * cluster_rate
        -0.08 * filler_rate
    )

    components = {
        "filler_frequency": round(frequency_score, 2),
        "filler_patterns": round(pattern_score, 2)
    }

    return {
        "score": round(sum(components.values()), 1),
        "maximum_score": 15,
        "status": "PROVISIONAL",
        "components": components,
        "metrics": {
            "word_count": word_count,
            "filler_count": filler_count,
            "filler_cluster_count": filler_cluster_count,
            "fillers_per_100_words": round(
                filler_rate, 2
            ),
            "clusters_per_100_words": round(
                cluster_rate, 2
            )
        }
    }

# ==========================================
# REPETITION SCORING ENGINE
# ==========================================

def score_repetition(
    word_count,
    word_repetition_count,
    phrase_repetition_count
):
    """
    Calculate provisional repetition score out of 15.

    word_repetition_count:
        Confirmed unnecessary word repetitions.

    phrase_repetition_count:
        Confirmed unnecessary phrase repetitions
        and speech restarts.

    Both categories must be mutually exclusive.
    """

    if (
        word_count < MIN_WORDS
        or word_repetition_count is None
        or phrase_repetition_count is None
    ):
        return {
            "score": None,
            "maximum_score": 15,
            "status": "INSUFFICIENT_DATA"
        }

    if not 0 <= word_repetition_count <= word_count:
        raise ValueError("Invalid word repetition count")

    if not 0 <= phrase_repetition_count <= word_count:
        raise ValueError("Invalid phrase repetition count")

    if (
        word_repetition_count + phrase_repetition_count
        > word_count
    ):
        raise ValueError("Invalid total repetition count")

    # Normalize repetitions per 100 words

    word_repetition_rate = (
        word_repetition_count / word_count * 100
    )

    phrase_repetition_rate = (
        phrase_repetition_count / word_count * 100
    )

    # 1. Word repetition - 8 marks

    word_score = 8 * math.exp(
        -0.25 * word_repetition_rate
    )

    # 2. Phrase repetition - 7 marks

    phrase_score = 7 * math.exp(
        -0.40 * phrase_repetition_rate
    )

    components = {
        "word_repetition": round(word_score, 2),
        "phrase_repetition": round(phrase_score, 2)
    }

    return {
        "score": round(sum(components.values()), 1),
        "maximum_score": 15,
        "status": "PROVISIONAL",
        "components": components,
        "metrics": {
            "word_count": word_count,
            "word_repetition_count": word_repetition_count,
            "phrase_repetition_count": phrase_repetition_count,
            "word_repetitions_per_100_words": round(
                word_repetition_rate, 2
            ),
            "phrase_repetitions_per_100_words": round(
                phrase_repetition_rate, 2
            )
        }
    }
def score_partial_fluency(
    word_count,
    duration_seconds,
    words_per_minute,
    medium_pauses_per_minute,
    long_pauses_per_minute,
    speech_ratio,
    audio_reliable
):

    result = {
        "score": None,
        "maximum_score": 20,
        "partial_score": None,
        "assessed_maximum_score": 0,
        "coverage_percentage": 0,
        "status": "INSUFFICIENT_DATA",
        "components": {}
    }

    eligible, reason = validate_recording(
        word_count,
        duration_seconds
    )

    if not eligible:
        result["reason"] = reason
        return result

    if not audio_reliable:
        result["reason"] = "Unreliable audio measurements"
        return result

    required_metrics = [
        words_per_minute,
        medium_pauses_per_minute,
        long_pauses_per_minute,
        speech_ratio
    ]

    if any(value is None for value in required_metrics):
        result["reason"] = "Missing required measurements"
        return result

    if not all(
        math.isfinite(value)
        for value in required_metrics
    ):
        result["reason"] = "Invalid measurement values"
        return result

    if (
        words_per_minute <= 0
        or medium_pauses_per_minute < 0
        or long_pauses_per_minute < 0
        or not 0 <= speech_ratio <= 1
    ):
        result["reason"] = "Measurements outside valid range"
        return result

    # Reuse existing deterministic formulas.
    # Zero variation is only a calculation placeholder.
    # The consistency component is explicitly discarded.

    calculated = score_fluency(
        word_count=word_count,
        duration_seconds=duration_seconds,
        words_per_minute=words_per_minute,
        medium_pauses_per_minute=medium_pauses_per_minute,
        long_pauses_per_minute=long_pauses_per_minute,
        speech_ratio=speech_ratio,
        pace_variation=0.0,
        audio_reliable=audio_reliable
    )

    if calculated.get("status") != "PROVISIONAL":
        result["reason"] = "Component calculation unsuccessful"
        return result

    components = {
        "speaking_pace":
            calculated["components"]["speaking_pace"],

        "pause_management":
            calculated["components"]["pause_management"],

        "speech_continuity":
            calculated["components"]["speech_continuity"],

        "pace_consistency": None
    }

    partial_score = round(
        sum(
            value
            for value in components.values()
            if value is not None
        ),
        2
    )

    result.update({
        "partial_score": partial_score,
        "assessed_maximum_score": 16,
        "coverage_percentage": 80.0,
        "status": "PARTIAL",
        "components": components,
        "missing_components": [
            "pace_consistency"
        ],
        "reason": "Word-level timestamps unavailable"
    })

    return result