"""Rank misconception candidates using AST evidence and note similarity."""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import math
from pathlib import Path
import re

from django.conf import settings

from explainer.features import extract_features
from explainer.models import Misconception
from explainer.preprocess import clean_note


@dataclass
class DetectionResult:
    misconception: object
    confidence: float
    alternatives: list
    features: dict
    needs_clarification: bool


@lru_cache(maxsize=1)
def _sentence_model():
    from sentence_transformers import SentenceTransformer

    model_name = settings.MATCHING_MODEL_NAME
    local_model = Path(model_name)
    if local_model.is_dir():
        model_name = str(local_model)
    else:
        from huggingface_hub import try_to_load_from_cache

        modules_path = try_to_load_from_cache(model_name, filename="modules.json")
        if not isinstance(modules_path, str):
            raise FileNotFoundError(f"No local cache for sentence-transformers model {model_name}")
        model_name = str(Path(modules_path).parent)
    return SentenceTransformer(
        model_name,
        model_kwargs={"local_files_only": True},
    )


def _sentence_transformer_similarities(note, examples):
    """Return local-model cosine scores, or None when no cached model is available."""
    try:
        import numpy as np
        model = _sentence_model()
        vectors = model.encode([clean_note(note)] + [clean_note(item) for item in examples])
        query = vectors[0]
        norms = np.linalg.norm(vectors, axis=1)
        denominators = norms[1:] * norms[0]
        scores = np.divide(
            vectors[1:] @ query,
            denominators,
            out=np.zeros(len(examples), dtype=float),
            where=denominators != 0,
        )
        return [float(max(0.0, min(1.0, score))) for score in scores]
    except (ImportError, OSError, ValueError, RuntimeError, TypeError):
        return None


def _tfidf_similarities(note, examples):
    """Return deterministic TF-IDF cosine scores using only the standard library."""

    cleaned = [clean_note(note)] + [clean_note(item) for item in examples]
    documents = [Counter(re.findall(r"(?u)\b\w+\b", text)) for text in cleaned]
    if not documents[0]:
        return [0.0] * len(examples)

    document_frequencies = Counter(
        token for document in documents for token in document
    )
    document_count = len(documents)
    inverse_document_frequencies = {
        token: math.log((1 + document_count) / (1 + frequency)) + 1
        for token, frequency in document_frequencies.items()
    }

    def weighted_vector(document):
        return {
            token: count * inverse_document_frequencies[token]
            for token, count in document.items()
        }

    vectors = [weighted_vector(document) for document in documents]
    query = vectors[0]
    query_norm = math.sqrt(sum(weight * weight for weight in query.values()))
    scores = []
    for vector in vectors[1:]:
        vector_norm = math.sqrt(sum(weight * weight for weight in vector.values()))
        denominator = query_norm * vector_norm
        dot_product = sum(
            weight * vector.get(token, 0.0)
            for token, weight in query.items()
        )
        scores.append(dot_product / denominator if denominator else 0.0)
    return scores


def _similarities(note, examples):
    backend = getattr(settings, "MATCHING_BACKEND", "auto")
    if backend not in {"tfidf", "auto", "sentence-transformers"}:
        raise ValueError(f"Unknown MATCHING_BACKEND: {backend}")
    if backend != "tfidf":
        scores = _sentence_transformer_similarities(note, examples)
        if scores is not None:
            return scores
    return _tfidf_similarities(note, examples)


def detect_misconception(code, note, expected_output=""):
    """Return a top match, top-three alternatives, and an evidence-based confidence."""
    features = extract_features(code, note, expected_output)
    code_weight = float(getattr(settings, "DETECTOR_CODE_WEIGHT", 0.4))
    text_weight = float(getattr(settings, "DETECTOR_TEXT_WEIGHT", 0.6))
    threshold = float(getattr(settings, "DETECTOR_CONFIDENCE_THRESHOLD", 0.45))
    misconceptions = list(
        Misconception.objects.prefetch_related("example_notes").order_by("pk")
    )
    examples_by_id = {
        item.pk: [example.text for example in item.example_notes.all()]
        for item in misconceptions
    }
    all_examples = [
        example for item in misconceptions for example in examples_by_id[item.pk]
    ]
    similarities = _similarities(note, all_examples) if all_examples else []
    ranked = []
    offset = 0
    for misconception in misconceptions:
        examples = examples_by_id[misconception.pk]
        text_score = max(similarities[offset:offset + len(examples)], default=0.0)
        offset += len(examples)
        code_score = 1.0 if features.get(misconception.code_signal, False) else 0.0
        score = max(0.0, min(1.0, code_weight * code_score + text_weight * text_score))
        ranked.append((score, misconception))

    ranked.sort(key=lambda result: (-result[0], result[1].pk))
    alternatives = [
        {"id": item.pk, "name": item.name, "confidence": round(score, 3)}
        for score, item in ranked[:3]
    ]
    confidence, candidate = ranked[0] if ranked else (0.0, None)
    if confidence < threshold:
        candidate = None
    return DetectionResult(
        misconception=candidate,
        confidence=round(confidence, 3),
        alternatives=alternatives,
        features=features,
        needs_clarification=bool(ranked and confidence < threshold),
    )
