import json
from pathlib import Path

import librosa
import numpy as np
from scipy.spatial.distance import cosine
from scipy.stats import pearsonr

METRIC_WEIGHTS = {
    "mfcc": 0.3,
    "chroma": 0.3,
    "spectral_centroid": 0.2,
    "tempo": 0.2,
}

DEFAULT_SR = 22050


def compare_audio(
    original_path: str,
    generated_path: str,
    sr: int = DEFAULT_SR,
) -> dict:
    y_orig, _ = librosa.load(original_path, sr=sr)
    y_gen, _ = librosa.load(generated_path, sr=sr)

    mfcc_sim = _mfcc_similarity(y_orig, y_gen, sr)
    chroma_sim = _chroma_similarity(y_orig, y_gen, sr)
    spectral_corr = _spectral_centroid_correlation(y_orig, y_gen, sr)
    tempo_result = _tempo_match(y_orig, y_gen, sr)

    spectral_normalized = max(0.0, spectral_corr)

    overall = (
        METRIC_WEIGHTS["mfcc"] * mfcc_sim
        + METRIC_WEIGHTS["chroma"] * chroma_sim
        + METRIC_WEIGHTS["spectral_centroid"] * spectral_normalized
        + METRIC_WEIGHTS["tempo"] * tempo_result["score"]
    )

    return {
        "original": str(Path(original_path).resolve()),
        "generated": str(Path(generated_path).resolve()),
        "metrics": {
            "mfcc_similarity": round(mfcc_sim, 4),
            "chroma_similarity": round(chroma_sim, 4),
            "spectral_centroid_correlation": round(spectral_corr, 4),
            "tempo_original": round(tempo_result["tempo_original"], 1),
            "tempo_generated": round(tempo_result["tempo_generated"], 1),
            "tempo_match": round(tempo_result["score"], 4),
        },
        "overall_similarity": round(overall, 4),
        "interpretation": _interpret_score(overall),
    }


def save_report(report: dict, output_path: str) -> str:
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return str(p)


def _mfcc_similarity(y1: np.ndarray, y2: np.ndarray, sr: int) -> float:
    mfcc1 = librosa.feature.mfcc(y=y1, sr=sr, n_mfcc=13)
    mfcc2 = librosa.feature.mfcc(y=y2, sr=sr, n_mfcc=13)

    mean1 = np.mean(mfcc1, axis=1)
    mean2 = np.mean(mfcc2, axis=1)

    dist = cosine(mean1, mean2)
    return float(max(0.0, 1.0 - dist))


def _chroma_similarity(y1: np.ndarray, y2: np.ndarray, sr: int) -> float:
    chroma1 = librosa.feature.chroma_cqt(y=y1, sr=sr)
    chroma2 = librosa.feature.chroma_cqt(y=y2, sr=sr)

    mean1 = np.mean(chroma1, axis=1)
    mean2 = np.mean(chroma2, axis=1)

    dist = cosine(mean1, mean2)
    return float(max(0.0, 1.0 - dist))


def _spectral_centroid_correlation(
    y1: np.ndarray, y2: np.ndarray, sr: int,
) -> float:
    sc1 = librosa.feature.spectral_centroid(y=y1, sr=sr)[0]
    sc2 = librosa.feature.spectral_centroid(y=y2, sr=sr)[0]

    min_len = min(len(sc1), len(sc2))
    if min_len < 10:
        return 0.0

    corr, _ = pearsonr(sc1[:min_len], sc2[:min_len])
    return float(corr) if not np.isnan(corr) else 0.0


def _tempo_match(
    y1: np.ndarray, y2: np.ndarray, sr: int,
) -> dict:
    import librosa.feature.rhythm
    tempo1 = float(librosa.feature.rhythm.tempo(y=y1, sr=sr)[0])
    tempo2 = float(librosa.feature.rhythm.tempo(y=y2, sr=sr)[0])

    max_tempo = max(tempo1, tempo2)
    score = 1.0 - abs(tempo1 - tempo2) / max_tempo if max_tempo > 0 else 0.0

    return {
        "tempo_original": tempo1,
        "tempo_generated": tempo2,
        "score": max(0.0, score),
    }


def _interpret_score(score: float) -> str:
    if score >= 0.8:
        return "Very similar -- strong stylistic match"
    if score >= 0.6:
        return "Moderately similar -- shares key characteristics"
    if score >= 0.4:
        return "Somewhat similar -- partial overlap"
    return "Low similarity -- significant divergence"
