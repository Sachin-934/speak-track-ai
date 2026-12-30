import math

from datetime import datetime, timezone


VERSION = "assessment-v2.1"

MIN_WORDS = 30

MIN_DURATION_SECONDS = 20


CATEGORY_WEIGHTS = {
    "grammar": 30,
    "vocabulary": 20,
    "fluency": 20,
    "filler_words": 15,
    "repetition": 15
}


def create_assessment_result(
    video_id=None,
    emp_id=None
):

    return {

        "assessment_version": VERSION,

        "video_id": video_id,

        "emp_id": emp_id,

        "status": "PENDING",

        "eligibility": {

            "eligible": None,

            "word_count": None,

            "duration_seconds": None,

            "reasons": []

        },

        "evidence": {

            "transcript_available": False,

            "audio_available": False,

            "word_timestamps_available": False,

            "audio_reliable": None

        },

        "measurements": {

            "transcript": None,

            "grammar": None,

            "vocabulary": None,

            "audio": None,

            "pace_consistency": None,

            "fluency": None,

            "filler_words": None,

            "repetition": None

        },

        "scores": {

            category: {

                "score": None,

                "maximum_score": maximum,

                "assessed_maximum_score": 0,

                "partial_score": None,

                "status": "PENDING"

            }

            for category, maximum
            in CATEGORY_WEIGHTS.items()

        },

        "overall_score": None,

        "maximum_score": 100,

        "assessed_maximum_score": 0,

        "partial_score": None,

        "coverage_percentage": 0,

        "performance_level": None,

        "review_reasons": [],

        "errors": [],

        "api_usage": {

            "grammar": False,

            "vocabulary": False,

            "filler_words": False,

            "repetition": False

        },

        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "completed_at": None

    }
def prepare_transcript_assessment(
    transcript,
    duration_seconds,
    measurement_module,
    video_id=None,
    emp_id=None
):

    result = create_assessment_result(
        video_id=video_id,
        emp_id=emp_id
    )

    reasons = []

    try:

        # Validate transcript input.

        if transcript is None:

            reasons.append("MISSING_TRANSCRIPT")

        elif not isinstance(transcript, str):

            reasons.append("INVALID_TRANSCRIPT_TYPE")

        elif not transcript.strip():

            reasons.append("EMPTY_TRANSCRIPT")

        else:

            result["evidence"][
                "transcript_available"
            ] = True

            transcript_metrics = (
                measurement_module
                .extract_transcript_metrics(transcript)
            )

            result["measurements"][
                "transcript"
            ] = transcript_metrics

            word_count = transcript_metrics[
                "word_count"
            ]

            result["eligibility"][
                "word_count"
            ] = word_count

            if word_count < MIN_WORDS:

                reasons.append(
                    "INSUFFICIENT_WORD_COUNT"
                )

        # Validate recording duration.

        if duration_seconds is None:

            reasons.append("MISSING_DURATION")

        elif isinstance(duration_seconds, bool):

            reasons.append("INVALID_DURATION")

        else:

            try:

                duration = float(duration_seconds)

                if not math.isfinite(duration):

                    reasons.append("INVALID_DURATION")

                elif duration <= 0:

                    reasons.append("INVALID_DURATION")

                else:

                    result["eligibility"][
                        "duration_seconds"
                    ] = duration

                    if duration < MIN_DURATION_SECONDS:

                        reasons.append(
                            "INSUFFICIENT_DURATION"
                        )

            except (
                TypeError,
                ValueError,
                OverflowError
            ):

                reasons.append("INVALID_DURATION")

        # Final eligibility decision.

        eligible = len(reasons) == 0

        result["eligibility"]["eligible"] = eligible

        result["eligibility"]["reasons"] = reasons

        result["status"] = (

            "ELIGIBLE"

            if eligible

            else "INSUFFICIENT_DATA"

        )

        result["review_reasons"].extend(reasons)

    except Exception as exc:

        result["status"] = "FAILED"

        result["eligibility"]["eligible"] = False

        result["eligibility"]["reasons"].append(
            "TRANSCRIPT_MEASUREMENT_FAILED"
        )

        result["review_reasons"].append(
            "TRANSCRIPT_MEASUREMENT_FAILED"
        )

        result["errors"].append({

            "stage": "transcript_preparation",

            "error_type": type(exc).__name__

        })

    return result
def prepare_audio_fluency_assessment(
    assessment,
    audio_path,
    word_timestamps_json,
    measurement_module,
    vad_model
):

    # Do not process ineligible recordings.

    if assessment["eligibility"]["eligible"] is not True:

        return assessment

    assessment["measurements"]["audio"] = None

    assessment["measurements"]["pace_consistency"] = None

    assessment["measurements"]["fluency"] = None

    assessment["evidence"]["audio_available"] = False

    assessment["evidence"]["audio_reliable"] = None

    assessment["evidence"][
        "word_timestamps_available"
    ] = False

    try:

        # Validate timestamp availability.

        timestamps = (
            measurement_module
            .parse_word_timestamps(
                word_timestamps_json
            )
        )

        assessment["evidence"][
            "word_timestamps_available"
        ] = bool(timestamps)

        # Validate audio availability.

        if not audio_path:

            assessment["review_reasons"].append(
                "MISSING_AUDIO"
            )

            assessment["measurements"]["fluency"] = {

                "status": "INSUFFICIENT_DATA",

                "reason": "MISSING_AUDIO"

            }

            return assessment

        assessment["evidence"][
            "audio_available"
        ] = True

        # Execute actual audio measurement.

        audio_metrics = (
            measurement_module
            .extract_audio_metrics_v2(
                audio_path,
                vad_model
            )
        )

        assessment["measurements"][
            "audio"
        ] = audio_metrics

        audio_reliable = (
            audio_metrics.get("status") == "PROVISIONAL"
            and audio_metrics.get("audio_reliable") is True
        )

        assessment["evidence"][
            "audio_reliable"
        ] = audio_reliable

        if not audio_reliable:

            assessment["review_reasons"].append(
                "UNRELIABLE_AUDIO"
            )

            assessment["measurements"]["fluency"] = {

                "status": "REQUIRES_REVIEW",

                "reason": "UNRELIABLE_AUDIO"

            }

            return assessment

        word_count = assessment[
            "eligibility"
        ]["word_count"]

        audio_duration = audio_metrics[
            "audio_duration_seconds"
        ]

        speaking_span = audio_metrics[
            "speaking_span_seconds"
        ]

        speech_duration = audio_metrics[
            "speech_duration_seconds"
        ]

        if speaking_span <= 0 or speech_duration <= 0:

            raise ValueError(
                "Invalid measured speech duration"
            )

        # Compare recorded duration with measured audio.

        recorded_duration = assessment[
            "eligibility"
        ]["duration_seconds"]

        duration_difference = abs(
            audio_duration - recorded_duration
        )

        duration_tolerance = max(
            1.0,
            recorded_duration * 0.05
        )

        if duration_difference > duration_tolerance:

            assessment["review_reasons"].append(
                "AUDIO_DURATION_MISMATCH"
            )

            assessment["measurements"]["fluency"] = {

                "status": "REQUIRES_REVIEW",

                "reason": "AUDIO_DURATION_MISMATCH",

                "duration_difference_seconds":
                    duration_difference

            }

            return assessment

        if audio_duration < MIN_DURATION_SECONDS:

            assessment["review_reasons"].append(
                "INSUFFICIENT_AUDIO_DURATION"
            )

            assessment["measurements"]["fluency"] = {

                "status": "INSUFFICIENT_DATA",

                "reason": "INSUFFICIENT_AUDIO_DURATION"

            }

            return assessment

        # Combine audio and transcript measurements.

        fluency_metrics = {

            "status": "PARTIAL",

            "word_count": word_count,

            "duration_seconds": audio_duration,

            "speaking_span_seconds": speaking_span,

            "speech_duration_seconds": speech_duration,

            "words_per_minute": round(
                word_count * 60 / speaking_span,
                2
            ),

            "articulation_rate": round(
                word_count * 60 / speech_duration,
                2
            ),

            "speech_ratio":
                audio_metrics["speech_ratio"],

            "medium_pauses_per_minute":
                audio_metrics[
                    "medium_pauses_per_minute"
                ],

            "long_pauses_per_minute":
                audio_metrics[
                    "long_pauses_per_minute"
                ],

            "audio_reliable": True,

            "pace_variation": None,

            "missing_components": [
                "pace_consistency"
            ],

            "assessable_maximum_score": 16

        }

        # Measure pace consistency when timestamps exist.

        if timestamps:

            pace_metrics = (
                measurement_module
                .extract_pace_consistency(

                    raw_timestamps=word_timestamps_json,

                    expected_word_count=word_count,

                    audio_duration_seconds=audio_duration

                )
            )

            assessment["measurements"][
                "pace_consistency"
            ] = pace_metrics

            if (
                pace_metrics.get("status")
                == "PROVISIONAL"

                and pace_metrics.get(
                    "pace_variation"
                ) is not None
            ):

                fluency_metrics[
                    "pace_variation"
                ] = pace_metrics["pace_variation"]

                fluency_metrics["status"] = (
                    "PROVISIONAL"
                )

                fluency_metrics[
                    "missing_components"
                ] = []

                fluency_metrics[
                    "assessable_maximum_score"
                ] = 20

            else:

                assessment["review_reasons"].append(
                    "PACE_CONSISTENCY_UNAVAILABLE"
                )

        else:

            assessment["review_reasons"].append(
                "MISSING_WORD_TIMESTAMPS"
            )

        assessment["measurements"][
            "fluency"
        ] = fluency_metrics

    except Exception as exc:

        assessment["measurements"]["fluency"] = {

            "status": "FAILED",

            "reason": "AUDIO_FLUENCY_MEASUREMENT_FAILED"

        }

        assessment["review_reasons"].append(
            "AUDIO_FLUENCY_MEASUREMENT_FAILED"
        )

        assessment["errors"].append({

            "stage": "audio_fluency_preparation",

            "error_type": type(exc).__name__,

            "error_message": str(exc)

        })

    return assessment
def prepare_grammar_vocabulary_assessment(
    assessment,
    measurement_module,
    grammar_tool,
    groq_client=None,
    grammar_system_prompt=None,
    vocabulary_system_prompt=None,
    allow_external_api=False
):

    if not assessment["eligibility"]["eligible"]:
        return assessment

    transcript = assessment["measurements"][
        "transcript"
    ]["normalized_transcript"]

    expected_word_count = assessment[
        "eligibility"
    ]["word_count"]

    category_configs = [

        (
            "grammar",
            lambda: measurement_module.extract_grammar_metrics(
                transcript=transcript,
                grammar_tool=grammar_tool
            ),
            measurement_module.analyze_contextual_grammar,
            grammar_system_prompt
        ),

        (
            "vocabulary",
            lambda: measurement_module.extract_vocabulary_metrics(
                transcript=transcript
            ),
            measurement_module.analyze_contextual_vocabulary,
            vocabulary_system_prompt
        )

    ]

    for category, local_function, contextual_function, prompt in (
        category_configs
    ):

        measurement = {

            "status": "PENDING",

            "word_count": expected_word_count,

            "local_measurement": None,

            "contextual_measurement": None,

            "scoring_inputs": None,

            "review_reasons": [],

            "measurement_source": None

        }

        assessment["measurements"][category] = measurement

        assessment["api_usage"][category] = False

        try:

            # 1. Execute local measurements

            local_result = local_function()

            measurement["local_measurement"] = local_result

            measurement["measurement_source"] = "local"

            if local_result.get("word_count") != expected_word_count:

                raise ValueError(
                    "Local measurement word count mismatch"
                )

            if local_result.get("status") != "PARTIAL":

                measurement["status"] = "REQUIRES_REVIEW"

                measurement["review_reasons"].append(
                    "LOCAL_MEASUREMENT_NOT_READY"
                )

                continue

            measurement["status"] = "PARTIAL"

            # 2. Check external API permission

            if not allow_external_api:

                measurement["review_reasons"].append(
                    "EXTERNAL_API_NOT_ENABLED"
                )

                continue

            if groq_client is None or not prompt:

                measurement["review_reasons"].append(
                    "CONTEXTUAL_DEPENDENCY_MISSING"
                )

                continue

            # 3. Execute contextual analysis

            assessment["api_usage"][category] = True

            contextual_result = contextual_function(

                transcript=transcript,

                groq_client=groq_client,

                system_prompt=prompt

            )

            # One bounded retry for invalid or uncertain linguistic output.
            if (contextual_result.get("status") == "REQUIRES_REVIEW"
                or contextual_result.get("rejected_findings")
                or contextual_result.get("uncertain_findings")):
                measurement["initial_contextual_measurement"] = contextual_result
                contextual_result = contextual_function(
                    transcript=transcript, groq_client=groq_client,
                    system_prompt=prompt + "\nRecheck exact transcript excerpts and avoid speculative or writing-only corrections. Preserve genuine uncertainty."
                )
                measurement["contextual_retry_count"] = 1

            measurement["contextual_measurement"] = (
                contextual_result
            )

            measurement["measurement_source"] = "local+groq"

            if contextual_result.get("status") != "PROVISIONAL":

                measurement["status"] = "REQUIRES_REVIEW"

                measurement["review_reasons"].append(
                    "CONTEXTUAL_MEASUREMENT_NOT_READY"
                )

                continue

            if contextual_result.get("word_count") != expected_word_count:

                raise ValueError(
                    "Contextual measurement word count mismatch"
                )

            if (
                contextual_result.get("rejected_findings")
                or contextual_result.get("uncertain_findings")
            ):

                measurement["status"] = "REQUIRES_REVIEW"

                measurement["review_reasons"].append(
                    "UNRESOLVED_CONTEXTUAL_FINDINGS"
                )

                continue

            # 4. Prepare grammar scoring inputs

            if category == "grammar":

                grammar_errors = contextual_result.get(
                    "grammar_errors"
                )

                structure_errors = contextual_result.get(
                    "structure_errors"
                )

                tense_errors = contextual_result.get(
                    "tense_errors"
                )

                sentence_count = contextual_result.get(
                    "sentence_count"
                )

                error_counts = [

                    grammar_errors,

                    structure_errors,

                    tense_errors

                ]

                if not all(
                    type(value) is int and value >= 0
                    for value in error_counts
                ):

                    raise ValueError(
                        "Invalid grammar error counts"
                    )

                if (
                    type(sentence_count) is not int
                    or sentence_count <= 0
                ):

                    raise ValueError(
                        "Invalid sentence count"
                    )

                if sentence_count != local_result.get(
                    "sentence_count"
                ):

                    raise ValueError(
                        "Sentence count mismatch"
                    )

                if sum(error_counts) != contextual_result.get(
                    "total_errors"
                ):

                    raise ValueError(
                        "Grammar error total mismatch"
                    )

                evidence = contextual_result.get("evidence")

                if not isinstance(evidence, list):

                    raise ValueError(
                        "Grammar evidence unavailable"
                    )

                if len(evidence) != sum(error_counts):

                    raise ValueError(
                        "Grammar evidence count mismatch"
                    )

                for error_category, expected_count in [

                    ("grammar", grammar_errors),

                    ("structure", structure_errors),

                    ("tense", tense_errors)

                ]:

                    actual_count = sum(

                        item.get("category") == error_category

                        for item in evidence

                    )

                    if actual_count != expected_count:

                        raise ValueError(
                            "Grammar category count mismatch"
                        )

                measurement["scoring_inputs"] = {

                    "word_count": expected_word_count,

                    "grammar_errors": grammar_errors,

                    "structure_errors": structure_errors,

                    "tense_errors": tense_errors,

                    "sentence_count": sentence_count

                }

            # 5. Prepare vocabulary scoring inputs

            elif category == "vocabulary":

                inappropriate_word_count = (
                    contextual_result.get(
                        "inappropriate_word_count"
                    )
                )

                vocabulary_range_ratio = (
                    contextual_result.get(
                        "vocabulary_range_ratio"
                    )
                )

                mattr = local_result.get("mattr")

                if (
                    type(inappropriate_word_count) is not int
                    or not 0 <= inappropriate_word_count <= expected_word_count
                ):

                    raise ValueError(
                        "Invalid inappropriate word count"
                    )

                if (
                    isinstance(vocabulary_range_ratio, bool)
                    or not isinstance(
                        vocabulary_range_ratio,
                        (int, float)
                    )
                    or not math.isfinite(vocabulary_range_ratio)
                    or not 0 <= vocabulary_range_ratio <= 1
                ):

                    raise ValueError(
                        "Invalid vocabulary range ratio"
                    )

                if (
                    isinstance(mattr, bool)
                    or not isinstance(mattr, (int, float))
                    or not math.isfinite(mattr)
                    or not 0 <= mattr <= 1
                ):

                    raise ValueError(
                        "Invalid MATTR measurement"
                    )

                contextual_mattr = contextual_result.get("mattr")

                if contextual_mattr is None or not math.isclose(
                    mattr,
                    contextual_mattr,
                    abs_tol=0.0001
                ):

                    raise ValueError(
                        "MATTR measurement mismatch"
                    )

                evidence = contextual_result.get("evidence")

                if (
                    not isinstance(evidence, list)
                    or len(evidence) != inappropriate_word_count
                ):

                    raise ValueError(
                        "Vocabulary evidence count mismatch"
                    )

                measurement["scoring_inputs"] = {

                    "transcript": transcript,

                    "inappropriate_word_count":
                        inappropriate_word_count,

                    "vocabulary_range_ratio":
                        vocabulary_range_ratio

                }

            measurement["status"] = "PROVISIONAL"

        except Exception as exc:

            measurement["status"] = "FAILED"

            measurement["scoring_inputs"] = None

            measurement["review_reasons"].append(
                "MEASUREMENT_ORCHESTRATION_FAILED"
            )

            assessment["errors"].append({

                "stage": f"{category}_preparation",

                "error_type": type(exc).__name__,

                "error_message": str(exc)

            })

        finally:

            for reason in measurement["review_reasons"]:

                full_reason = f"{category.upper()}_{reason}"

                if full_reason not in assessment["review_reasons"]:

                    assessment["review_reasons"].append(
                        full_reason
                    )

            measurement["measured_at"] = (
                datetime.now(timezone.utc).isoformat()
            )

    grammar = assessment["measurements"]["grammar"]
    vocabulary = assessment["measurements"]["vocabulary"]
    if grammar.get("status") == vocabulary.get("status") == "PROVISIONAL":
        retained, excluded = measurement_module.reconcile_linguistic_findings(
            transcript, grammar["contextual_measurement"], vocabulary["contextual_measurement"]
        )
        context = vocabulary["contextual_measurement"]
        context["excluded_duplicate_findings"] = excluded
        context["evidence"] = retained
        context["inappropriate_word_count"] = len(retained)
        vocabulary["scoring_inputs"]["inappropriate_word_count"] = len(retained)

    return assessment

def prepare_filler_repetition_assessment(
    assessment,
    measurement_module,
    groq_client=None,
    filler_system_prompt=None,
    repetition_system_prompt=None,
    allow_external_api=False
):

    if not assessment["eligibility"]["eligible"]:
        return assessment

    transcript = assessment["measurements"][
        "transcript"
    ]["normalized_transcript"]

    word_count = assessment["eligibility"]["word_count"]

    # Initialize measurement containers

    for category in ["filler_words", "repetition"]:

        assessment["measurements"][category] = {

            "status": "PENDING",

            "word_count": word_count,

            "local_measurement": None,

            "contextual_measurement": None,

            "cluster_measurement": None,

            "scoring_inputs": None,

            "measurement_source": None,

            "review_reasons": []

        }

        assessment["api_usage"][category] = False

    filler = assessment["measurements"]["filler_words"]

    repetition = assessment["measurements"]["repetition"]

    filler_result = None

    def validate_word_count(result):

        if result.get("word_count") != word_count:

            raise ValueError(
                "Measurement word count mismatch"
            )

    def record_failure(category, measurement, exc):

        measurement["status"] = "FAILED"

        measurement["scoring_inputs"] = None

        measurement["review_reasons"].append(
            "MEASUREMENT_ORCHESTRATION_FAILED"
        )

        assessment["errors"].append({

            "stage": f"{category}_preparation",

            "error_type": type(exc).__name__,

            "error_message": str(exc)

        })

    # ==========================================
    # 1. FILLER MEASUREMENT
    # ==========================================

    try:

        local_filler = (
            measurement_module.extract_filler_candidates(
                transcript=transcript
            )
        )

        filler["local_measurement"] = local_filler

        filler["measurement_source"] = "local"

        validate_word_count(local_filler)

        if local_filler.get("status") != "PARTIAL":

            filler["status"] = "REQUIRES_REVIEW"

            filler["review_reasons"].append(
                "LOCAL_MEASUREMENT_NOT_READY"
            )

        else:

            filler["status"] = "PARTIAL"

            candidate_count = local_filler[
                "contextual_candidate_count"
            ]

            can_classify = True

            if candidate_count > 0:

                if not allow_external_api:

                    can_classify = False

                    filler["review_reasons"].append(
                        "EXTERNAL_API_NOT_ENABLED"
                    )

                elif (
                    groq_client is None
                    or not filler_system_prompt
                ):

                    can_classify = False

                    filler["review_reasons"].append(
                        "CONTEXTUAL_DEPENDENCY_MISSING"
                    )

            if can_classify:

                # No external client is supplied
                # when contextual candidates are absent.

                assessment["api_usage"]["filler_words"] = (
                    candidate_count > 0
                )

                filler_result = (
                    measurement_module.analyze_contextual_fillers(

                        transcript=transcript,

                        groq_client=(
                            groq_client
                            if candidate_count > 0
                            else None
                        ),

                        system_prompt=filler_system_prompt

                    )
                )

                filler["contextual_measurement"] = (
                    filler_result
                )

                filler["measurement_source"] = (
                    filler_result.get("classification_source")
                    or "local"
                )

                validate_word_count(filler_result)

                if (
                    filler_result.get("status")
                    != "PROVISIONAL"
                    or filler_result.get("uncertain_candidates")
                ):

                    filler["status"] = "REQUIRES_REVIEW"

                    filler["review_reasons"].append(
                        "FILLER_CLASSIFICATION_NOT_READY"
                    )

                else:

                    hesitation = filler_result.get(
                        "hesitation_fillers", []
                    )

                    confirmed = filler_result.get(
                        "confirmed_contextual_fillers", []
                    )

                    meaningful = filler_result.get(
                        "meaningful_candidates", []
                    )

                    filler_count = filler_result.get(
                        "filler_count"
                    )

                    if (
                        type(filler_count) is not int
                        or not 0 <= filler_count <= word_count
                    ):

                        raise ValueError(
                            "Invalid filler count"
                        )

                    if filler_count != (
                        len(hesitation) + len(confirmed)
                    ):

                        raise ValueError(
                            "Filler evidence count mismatch"
                        )

                    if candidate_count != (
                        len(confirmed) + len(meaningful)
                    ):

                        raise ValueError(
                            "Incomplete contextual classification"
                        )

                    clusters = (
                        measurement_module.extract_filler_clusters(
                            filler_result=filler_result
                        )
                    )

                    filler["cluster_measurement"] = clusters

                    validate_word_count(clusters)

                    if clusters.get("status") != "PROVISIONAL":

                        filler["status"] = "REQUIRES_REVIEW"

                        filler["review_reasons"].append(
                            "FILLER_CLUSTER_MEASUREMENT_NOT_READY"
                        )

                    else:

                        cluster_count = clusters.get(
                            "filler_cluster_count"
                        )

                        if (
                            type(cluster_count) is not int
                            or not 0 <= cluster_count <= filler_count // 2
                        ):

                            raise ValueError(
                                "Invalid filler cluster count"
                            )

                        if clusters.get("filler_count") != filler_count:

                            raise ValueError(
                                "Cluster filler count mismatch"
                            )

                        if (
                            clusters["clustered_filler_count"]
                            + clusters["isolated_filler_count"]
                            != filler_count
                        ):

                            raise ValueError(
                                "Cluster distribution mismatch"
                            )

                        filler["scoring_inputs"] = {

                            "word_count": word_count,

                            "filler_count": filler_count,

                            "filler_cluster_count": cluster_count

                        }

                        filler["status"] = "PROVISIONAL"

    except Exception as exc:

        record_failure("filler_words", filler, exc)

    # ==========================================
    # 2. REPETITION MEASUREMENT
    # ==========================================

    try:

        filler_ready = (

            filler["status"] == "PROVISIONAL"

            and filler_result is not None

        )

        local_repetition = (
            measurement_module.extract_repetition_metrics(

                transcript=transcript,

                filler_result=(
                    filler_result
                    if filler_ready
                    else None
                )

            )
        )

        repetition["local_measurement"] = local_repetition

        repetition["measurement_source"] = "local"

        validate_word_count(local_repetition)

        if not filler_ready:

            repetition["status"] = "PARTIAL"

            repetition["review_reasons"].append(
                "FILLER_CLASSIFICATION_INCOMPLETE"
            )

        elif (
            local_repetition.get("status") != "PARTIAL"
            or local_repetition.get(
                "filler_reconciliation_status"
            ) != "COMPLETED"
        ):

            repetition["status"] = "REQUIRES_REVIEW"

            repetition["review_reasons"].append(
                "FILLER_RECONCILIATION_INCOMPLETE"
            )

        else:

            repetition["status"] = "PARTIAL"

            prepared_candidates = (
                measurement_module.prepare_repetition_candidates(

                    measurement=local_repetition,

                    filler_result=filler_result

                )
            )

            candidate_count = len(prepared_candidates)

            can_classify = True

            if any(
                item.get("partial_filler_overlap")
                for item in prepared_candidates
            ):

                can_classify = False

                repetition["status"] = "REQUIRES_REVIEW"

                repetition["review_reasons"].append(
                    "PARTIAL_FILLER_OVERLAP"
                )

            elif candidate_count > 0:

                if not allow_external_api:

                    can_classify = False

                    repetition["review_reasons"].append(
                        "EXTERNAL_API_NOT_ENABLED"
                    )

                elif (
                    groq_client is None
                    or not repetition_system_prompt
                ):

                    can_classify = False

                    repetition["review_reasons"].append(
                        "CONTEXTUAL_DEPENDENCY_MISSING"
                    )

            if can_classify:

                assessment["api_usage"]["repetition"] = (
                    candidate_count > 0
                )

                repetition_result = (
                    measurement_module.analyze_contextual_repetitions_v2(

                        transcript=transcript,

                        groq_client=(
                            groq_client
                            if candidate_count > 0
                            else None
                        ),

                        system_prompt=repetition_system_prompt,

                        filler_result=filler_result

                    )
                )

                repetition["contextual_measurement"] = (
                    repetition_result
                )

                repetition["measurement_source"] = (
                    repetition_result.get("classification_source")
                    or "local"
                )

                validate_word_count(repetition_result)

                if (
                    repetition_result.get("status")
                    != "PROVISIONAL"
                    or repetition_result.get("uncertain_candidates")
                ):

                    repetition["status"] = "REQUIRES_REVIEW"

                    repetition["review_reasons"].append(
                        "REPETITION_CLASSIFICATION_NOT_READY"
                    )

                else:

                    if repetition_result.get(
                        "filler_reconciliation_status"
                    ) != "COMPLETED":

                        raise ValueError(
                            "Final filler reconciliation incomplete"
                        )

                    word_repetitions = repetition_result.get(
                        "word_repetition_count"
                    )

                    phrase_repetitions = repetition_result.get(
                        "phrase_repetition_count"
                    )

                    if not all(

                        type(value) is int and value >= 0

                        for value in [
                            word_repetitions,
                            phrase_repetitions
                        ]

                    ):

                        raise ValueError(
                            "Invalid repetition counts"
                        )

                    if (
                        word_repetitions + phrase_repetitions
                        > word_count
                    ):

                        raise ValueError(
                            "Repetition count exceeds word count"
                        )

                    resolution = repetition_result.get(
                        "overlap_resolution"
                    )

                    if (
                        not isinstance(resolution, dict)
                        or resolution.get("status") != "PROVISIONAL"
                    ):

                        raise ValueError(
                            "Overlap resolution unavailable"
                        )

                    if (
                        resolution.get("word_repetition_count")
                        != word_repetitions
                        or resolution.get("phrase_repetition_count")
                        != phrase_repetitions
                    ):

                        raise ValueError(
                            "Overlap resolution count mismatch"
                        )

                    word_positions = set(
                        resolution["counted_word_positions"]
                    )

                    phrase_positions = set(
                        resolution["counted_phrase_positions"]
                    )

                    filler_positions = set()

                    for item in (

                        filler_result["hesitation_fillers"]

                        + filler_result[
                            "confirmed_contextual_fillers"
                        ]

                    ):

                        filler_positions.update(
                            range(
                                item["token_start"],
                                item["token_end"]
                            )
                        )

                    if word_positions & phrase_positions:

                        raise ValueError(
                            "Duplicate repetition evidence"
                        )

                    if filler_positions & (
                        word_positions | phrase_positions
                    ):

                        raise ValueError(
                            "Filler and repetition evidence overlap"
                        )

                    if len(word_positions) != word_repetitions:

                        raise ValueError(
                            "Word repetition evidence mismatch"
                        )

                    if any(
                        position < 0 or position >= word_count
                        for position in (
                            word_positions | phrase_positions
                        )
                    ):

                        raise ValueError(
                            "Invalid repetition token positions"
                        )

                    repetition["scoring_inputs"] = {

                        "word_count": word_count,

                        "word_repetition_count": word_repetitions,

                        "phrase_repetition_count": phrase_repetitions

                    }

                    repetition["status"] = "PROVISIONAL"

    except Exception as exc:

        record_failure("repetition", repetition, exc)

    # ==========================================
    # 3. FINALIZE MEASUREMENT EVIDENCE
    # ==========================================

    for category in ["filler_words", "repetition"]:

        measurement = assessment["measurements"][category]

        for reason in measurement["review_reasons"]:

            full_reason = f"{category.upper()}_{reason}"

            if full_reason not in assessment["review_reasons"]:

                assessment["review_reasons"].append(
                    full_reason
                )

        measurement["measured_at"] = (
            datetime.now(timezone.utc).isoformat()
        )

    return assessment
def run_measurement_assessment(
    transcript,
    duration_seconds,
    measurement_module,
    audio_path=None,
    word_timestamps_json=None,
    vad_model=None,
    grammar_tool=None,
    groq_client=None,
    grammar_system_prompt=None,
    vocabulary_system_prompt=None,
    filler_system_prompt=None,
    repetition_system_prompt=None,
    allow_external_api=False,
    video_id=None,
    emp_id=None
):

    import time

    start_time = time.perf_counter()

    # ==========================================
    # 1. TRANSCRIPT PREPARATION
    # ==========================================

    assessment = prepare_transcript_assessment(

        transcript=transcript,

        duration_seconds=duration_seconds,

        measurement_module=measurement_module,

        video_id=video_id,

        emp_id=emp_id

    )

    assessment["measurement_summary"] = {

        "total_categories": 5,

        "ready_categories": 0,

        "partial_categories": 0,

        "review_categories": 0,

        "failed_categories": 0,

        "insufficient_categories": 0,

        "not_assessed_categories": 5,

        "category_statuses": {},

        "potentially_assessable_marks": 0,

        "contextual_invocations_attempted": 0,

        "processing_seconds": None,

        "external_api_enabled": (
            allow_external_api is True
        )

    }

    summary = assessment["measurement_summary"]

    # Stop processing ineligible recordings

    if assessment["eligibility"]["eligible"] is not True:

        summary["category_statuses"] = {

            category: "NOT_ASSESSED"

            for category in CATEGORY_WEIGHTS

        }

        summary["processing_seconds"] = round(

            time.perf_counter() - start_time,

            2

        )

        assessment["completed_at"] = (
            datetime.now(timezone.utc).isoformat()
        )

        return assessment

    # ==========================================
    # 2. AUDIO AND FLUENCY MEASUREMENT
    # ==========================================

    try:

        assessment = prepare_audio_fluency_assessment(

            assessment=assessment,

            audio_path=audio_path,

            word_timestamps_json=word_timestamps_json,

            measurement_module=measurement_module,

            vad_model=vad_model

        )

    except Exception as exc:

        assessment["measurements"]["fluency"] = {

            "status": "FAILED",

            "reason": "AUDIO_ORCHESTRATION_FAILED"

        }

        assessment["review_reasons"].append(
            "AUDIO_ORCHESTRATION_FAILED"
        )

        assessment["errors"].append({

            "stage": "audio_fluency_orchestration",

            "error_type": type(exc).__name__,

            "error_message": str(exc)

        })

    # ==========================================
    # 3. GRAMMAR AND VOCABULARY MEASUREMENT
    # ==========================================

    try:

        assessment = prepare_grammar_vocabulary_assessment(

            assessment=assessment,

            measurement_module=measurement_module,

            grammar_tool=grammar_tool,

            groq_client=groq_client,

            grammar_system_prompt=grammar_system_prompt,

            vocabulary_system_prompt=vocabulary_system_prompt,

            allow_external_api=(
                allow_external_api is True
            )

        )

    except Exception as exc:

        for category in ["grammar", "vocabulary"]:

            measurement = assessment[
                "measurements"
            ].get(category)

            if (
                not isinstance(measurement, dict)
                or measurement.get("status")
                != "PROVISIONAL"
            ):

                assessment["measurements"][category] = {

                    "status": "FAILED",

                    "scoring_inputs": None,

                    "review_reasons": [
                        "ORCHESTRATION_FAILED"
                    ]

                }

        assessment["review_reasons"].append(
            "GRAMMAR_VOCABULARY_ORCHESTRATION_FAILED"
        )

        assessment["errors"].append({

            "stage": "grammar_vocabulary_orchestration",

            "error_type": type(exc).__name__,

            "error_message": str(exc)

        })

    # ==========================================
    # 4. FILLER AND REPETITION MEASUREMENT
    # ==========================================

    try:

        assessment = prepare_filler_repetition_assessment(

            assessment=assessment,

            measurement_module=measurement_module,

            groq_client=groq_client,

            filler_system_prompt=filler_system_prompt,

            repetition_system_prompt=repetition_system_prompt,

            allow_external_api=(
                allow_external_api is True
            )

        )

    except Exception as exc:

        for category in ["filler_words", "repetition"]:

            measurement = assessment[
                "measurements"
            ].get(category)

            if (
                not isinstance(measurement, dict)
                or measurement.get("status")
                != "PROVISIONAL"
            ):

                assessment["measurements"][category] = {

                    "status": "FAILED",

                    "scoring_inputs": None,

                    "review_reasons": [
                        "ORCHESTRATION_FAILED"
                    ]

                }

        assessment["review_reasons"].append(
            "FILLER_REPETITION_ORCHESTRATION_FAILED"
        )

        assessment["errors"].append({

            "stage": "filler_repetition_orchestration",

            "error_type": type(exc).__name__,

            "error_message": str(exc)

        })

    # ==========================================
    # 5. MEASUREMENT STATUS VALIDATION
    # ==========================================

    category_statuses = {}

    potentially_assessable_marks = 0

    allowed_statuses = {

        "PROVISIONAL",

        "PARTIAL",

        "REQUIRES_REVIEW",

        "FAILED",

        "INSUFFICIENT_DATA"

    }

    for category, maximum_score in CATEGORY_WEIGHTS.items():

        measurement = assessment[
            "measurements"
        ].get(category)

        if not isinstance(measurement, dict):

            category_statuses[category] = "NOT_ASSESSED"

            continue

        status = measurement.get("status")

        if status not in allowed_statuses:

            status = "REQUIRES_REVIEW"

            assessment["review_reasons"].append(
                f"{category.upper()}_INVALID_MEASUREMENT_STATUS"
            )

        # Validate provisional measurement readiness

        if status == "PROVISIONAL":

            if category == "fluency":

                required_fields = [

                    "word_count",

                    "duration_seconds",

                    "words_per_minute",

                    "medium_pauses_per_minute",

                    "long_pauses_per_minute",

                    "speech_ratio",

                    "pace_variation"

                ]

                inputs_available = all(

                    measurement.get(field) is not None

                    for field in required_fields

                )

                inputs_available = (

                    inputs_available

                    and measurement.get(
                        "audio_reliable"
                    ) is True

                )

            else:

                inputs_available = (

                    isinstance(
                        measurement.get("scoring_inputs"),
                        dict
                    )

                    and bool(
                        measurement["scoring_inputs"]
                    )

                )

            if inputs_available:

                potentially_assessable_marks += maximum_score

            else:

                status = "REQUIRES_REVIEW"

                assessment["review_reasons"].append(
                    f"{category.upper()}_SCORING_INPUTS_MISSING"
                )

        # Preserve partial fluency coverage

        elif (
            category == "fluency"
            and status == "PARTIAL"
        ):

            required_partial_fields = [

                "word_count",

                "duration_seconds",

                "words_per_minute",

                "medium_pauses_per_minute",

                "long_pauses_per_minute",

                "speech_ratio"

            ]

            partial_inputs_available = all(

                measurement.get(field) is not None

                for field in required_partial_fields

            )

            if (

                partial_inputs_available

                and measurement.get(
                    "audio_reliable"
                ) is True

                and measurement.get(
                    "assessable_maximum_score"
                ) == 16

            ):

                potentially_assessable_marks += 16

            else:

                status = "REQUIRES_REVIEW"

                assessment["review_reasons"].append(
                    "FLUENCY_PARTIAL_INPUTS_MISSING"
                )

        measurement["status"] = status

        category_statuses[category] = status

    # ==========================================
    # 6. BUILD MEASUREMENT SUMMARY
    # ==========================================

    summary = assessment["measurement_summary"]

    summary["category_statuses"] = category_statuses

    statuses = list(category_statuses.values())

    summary["ready_categories"] = statuses.count(
        "PROVISIONAL"
    )

    summary["partial_categories"] = statuses.count(
        "PARTIAL"
    )

    summary["review_categories"] = statuses.count(
        "REQUIRES_REVIEW"
    )

    summary["failed_categories"] = statuses.count(
        "FAILED"
    )

    summary["insufficient_categories"] = statuses.count(
        "INSUFFICIENT_DATA"
    )

    summary["not_assessed_categories"] = statuses.count(
        "NOT_ASSESSED"
    )

    summary["potentially_assessable_marks"] = (
        potentially_assessable_marks
    )

    summary["contextual_invocations_attempted"] = sum(

        value is True

        for value in assessment["api_usage"].values()

    )

    # ==========================================
    # 7. FINAL ASSESSMENT STATUS
    # ==========================================

    if (

        summary["ready_categories"] == 5

        and potentially_assessable_marks == 100

        and not assessment["errors"]

        and not assessment["review_reasons"]

    ):

        assessment["status"] = "MEASUREMENTS_READY"

    elif (
        summary["failed_categories"] > 0
        or assessment["errors"]
    ):

        assessment["status"] = "FAILED"

    elif (
        summary["review_categories"] > 0
    ):

        assessment["status"] = "REQUIRES_REVIEW"

    else:

        assessment["status"] = "PARTIAL"

    # Remove duplicate review reasons

    assessment["review_reasons"] = list(

        dict.fromkeys(
            assessment["review_reasons"]
        )

    )

    # ==========================================
    # 8. FINALIZE MEASUREMENT EXECUTION
    # ==========================================

    summary["processing_seconds"] = round(

        time.perf_counter() - start_time,

        2

    )

    assessment["completed_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    return assessment
def run_scoring_assessment(
    assessment,
    scoring_module
):

    from copy import deepcopy

    result = deepcopy(assessment)

    # Reset scoring outputs

    result["overall_score"] = None
    result["partial_score"] = None
    result["performance_level"] = None
    result["assessed_maximum_score"] = 0
    result["coverage_percentage"] = 0

    result["measurement_status"] = result["status"]

    result["scoring_version"] = scoring_module.VERSION

    for category, maximum in CATEGORY_WEIGHTS.items():

        result["scores"][category] = {
            "score": None,
            "maximum_score": maximum,
            "assessed_maximum_score": 0,
            "partial_score": None,
            "status": "NOT_ASSESSED",
            "details": None
        }

    # Stop scoring ineligible recordings

    if result["eligibility"]["eligible"] is not True:

        result["completed_at"] = (
            datetime.now(timezone.utc).isoformat()
        )

        return result

    scoring_functions = {
        "grammar": scoring_module.score_grammar,
        "vocabulary": scoring_module.score_vocabulary,
        "filler_words": scoring_module.score_fillers,
        "repetition": scoring_module.score_repetition
    }

    assessed_marks = 0
    earned_marks = 0.0

    # ==========================================
    # CATEGORY SCORING
    # ==========================================

    for category, maximum in CATEGORY_WEIGHTS.items():

        measurement = result["measurements"].get(
            category
        )

        category_result = result["scores"][category]

        if not isinstance(measurement, dict):
            continue

        status = measurement.get("status")

        category_result["status"] = status

        try:

            # ==================================
            # FLUENCY SCORING
            # ==================================

            if category == "fluency":

                if status not in [
                    "PROVISIONAL",
                    "PARTIAL"
                ]:
                    continue

                fluency_inputs = {
                    "word_count":
                        measurement["word_count"],

                    "duration_seconds":
                        measurement["duration_seconds"],

                    "words_per_minute":
                        measurement["words_per_minute"],

                    "medium_pauses_per_minute":
                        measurement["medium_pauses_per_minute"],

                    "long_pauses_per_minute":
                        measurement["long_pauses_per_minute"],

                    "speech_ratio":
                        measurement["speech_ratio"],

                    "audio_reliable":
                        measurement["audio_reliable"]
                }

                if status == "PROVISIONAL":

                    fluency_inputs["pace_variation"] = (
                        measurement["pace_variation"]
                    )

                    score_result = (
                        scoring_module.score_fluency(
                            **fluency_inputs
                        )
                    )

                    assessed_maximum = 20

                    earned_score = score_result.get(
                        "score"
                    )

                else:

                    score_result = (
                        scoring_module.score_partial_fluency(
                            **fluency_inputs
                        )
                    )

                    assessed_maximum = (
                        score_result.get(
                            "assessed_maximum_score",
                            0
                        )
                    )

                    earned_score = score_result.get(
                        "partial_score"
                    )

                    if (
                        assessed_maximum != 16
                        or score_result.get("score")
                        is not None
                    ):
                        raise ValueError(
                            "Invalid partial fluency result"
                        )

            # ==================================
            # OTHER CATEGORY SCORING
            # ==================================

            else:

                if status != "PROVISIONAL":
                    continue

                scoring_inputs = measurement.get(
                    "scoring_inputs"
                )

                if not isinstance(scoring_inputs, dict):
                    raise ValueError(
                        "Missing scoring inputs"
                    )

                score_result = scoring_functions[
                    category
                ](
                    **scoring_inputs
                )

                assessed_maximum = maximum

                earned_score = score_result.get(
                    "score"
                )

            # ==================================
            # SCORE VALIDATION
            # ==================================

            category_result["details"] = score_result

            if earned_score is None:

                category_result["status"] = (
                    "INSUFFICIENT_DATA"
                )

                continue

            if (
                isinstance(earned_score, bool)
                or not isinstance(
                    earned_score,
                    (int, float)
                )
                or not math.isfinite(earned_score)
                or not 0 <= earned_score <= assessed_maximum
            ):

                raise ValueError(
                    "Invalid category score"
                )

            if not 0 < assessed_maximum <= maximum:

                raise ValueError(
                    "Invalid assessed maximum"
                )

            category_result[
                "assessed_maximum_score"
            ] = assessed_maximum

            if assessed_maximum == maximum:

                category_result["score"] = earned_score

                category_result["status"] = "SCORED"

            else:

                category_result["partial_score"] = (
                    earned_score
                )

                category_result["status"] = "PARTIAL"

            assessed_marks += assessed_maximum

            earned_marks += earned_score

        except Exception as exc:

            category_result["score"] = None

            category_result["partial_score"] = None

            category_result["assessed_maximum_score"] = 0

            category_result["status"] = "FAILED"

            result["errors"].append({
                "stage": f"{category}_scoring",
                "error_type": type(exc).__name__,
                "error_message": str(exc)
            })

            result["review_reasons"].append(
                f"{category.upper()}_SCORING_FAILED"
            )

    # ==========================================
    # OVERALL SCORE CALCULATION
    # ==========================================

    result["assessed_maximum_score"] = assessed_marks

    result["coverage_percentage"] = round(
        assessed_marks / 100 * 100,
        2
    )

    full_scores_available = all(

        item["score"] is not None

        for item in result["scores"].values()

    )

    if (
        assessed_marks == 100
        and full_scores_available
        and not result["errors"]
        and not result["review_reasons"]
    ):

        category_scores = {

            category: item["score"]

            for category, item
            in result["scores"].items()

        }

        overall = scoring_module.calculate_overall_score(
            category_scores
        )

        if (
            overall is not None
            and math.isfinite(overall)
            and 0 <= overall <= 100
        ):

            result["overall_score"] = overall

            result["performance_level"] = (
                scoring_module.get_performance_level(
                    overall
                )
            )

            result["status"] = "COMPLETED"

        else:

            result["status"] = "FAILED"

            result["review_reasons"].append(
                "INVALID_OVERALL_SCORE"
            )

    else:

        if assessed_marks > 0:

            result["partial_score"] = round(
                earned_marks,
                1
            )

        if result["errors"]:

            result["status"] = "FAILED"

        elif any(
            item["status"] == "REQUIRES_REVIEW"
            for item in result["scores"].values()
        ):

            result["status"] = "REQUIRES_REVIEW"

        else:

            result["status"] = "PARTIAL"

    result["review_reasons"] = list(
        dict.fromkeys(
            result["review_reasons"]
        )
    )

    result["completed_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    return result
def run_speech_assessment(
    transcript,
    duration_seconds,
    measurement_module,
    scoring_module,
    audio_path=None,
    word_timestamps_json=None,
    vad_model=None,
    grammar_tool=None,
    groq_client=None,
    grammar_system_prompt=None,
    vocabulary_system_prompt=None,
    filler_system_prompt=None,
    repetition_system_prompt=None,
    allow_external_api=False,
    video_id=None,
    emp_id=None
):

    measurement_result = run_measurement_assessment(

        transcript=transcript,

        duration_seconds=duration_seconds,

        measurement_module=measurement_module,

        audio_path=audio_path,

        word_timestamps_json=word_timestamps_json,

        vad_model=vad_model,

        grammar_tool=grammar_tool,

        groq_client=groq_client,

        grammar_system_prompt=grammar_system_prompt,

        vocabulary_system_prompt=vocabulary_system_prompt,

        filler_system_prompt=filler_system_prompt,

        repetition_system_prompt=repetition_system_prompt,

        allow_external_api=allow_external_api,

        video_id=video_id,

        emp_id=emp_id

    )

    return run_scoring_assessment(

        assessment=measurement_result,

        scoring_module=scoring_module

    )

