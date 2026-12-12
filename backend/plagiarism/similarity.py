"""Cosine similarity, sentence-level matching and passage-level matching."""
from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np

from .config import (LABEL_EXACT, LABEL_NONE, LABEL_PARAPHRASE, LABEL_SIMILAR, Settings)
from .embeddings import Embedder
from .preprocessing import Sentence


# Result of matching ONE suspected sentence against the original document.
@dataclass
class SentenceMatch:
    suspect_number: int
    suspect_text: str
    original_number: int
    original_text: str
    cosine: float
    lexical_overlap: float   # Jaccard overlap of word sets (0-1): high = shared wording
    label: str


# Result of matching a BLOCK of consecutive suspected sentences against a block in the original.
@dataclass
class PassageMatch:
    suspect_start: int
    suspect_end: int
    original_start: int
    original_end: int
    suspect_text: str
    original_text: str
    cosine: float


# Cosine similarity measures the angle between two vectors:
# 1 = same direction (same meaning), 0 = unrelated.
def cosine_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Pairwise cosine similarity, shape (len(a), len(b)). Safe for zero vectors."""
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)), dtype=np.float32)
    # Divide each vector by its length so that a dot product equals cosine similarity.
    an = a / np.clip(np.linalg.norm(a, axis=1, keepdims=True), 1e-12, None)
    bn = b / np.clip(np.linalg.norm(b, axis=1, keepdims=True), 1e-12, None)
    # One matrix multiplication compares EVERY suspect sentence with EVERY original sentence.
    return np.clip(an @ bn.T, -1.0, 1.0)


# Jaccard overlap = shared words / all distinct words. It shows whether the WORDING is
# similar, while cosine shows whether the MEANING is similar.
def lexical_overlap(a_norm: str, b_norm: str) -> float:
    sa, sb = set(a_norm.split()), set(b_norm.split())
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


# Turn a cosine score into a label using the thresholds from Settings.
def classify(cosine: float, settings: Settings) -> str:
    """Label a non-exact pair by cosine similarity."""
    if cosine >= settings.paraphrase_threshold:
        return LABEL_PARAPHRASE
    if cosine >= settings.similar_threshold:
        return LABEL_SIMILAR
    return LABEL_NONE


# Core of the checker: for every suspected sentence, find its closest original sentence.
def find_sentence_matches(original: List[Sentence], suspect: List[Sentence],
                          original_emb: np.ndarray, suspect_emb: np.ndarray,
                          settings: Settings) -> List[SentenceMatch]:
    """For every suspect sentence, find its best match in the original document.

    Exact matches are decided on normalised text (case/punctuation/spacing ignored),
    not on embeddings. Everything else is labelled by cosine similarity.
    """
    sim = cosine_matrix(suspect_emb, original_emb)
    # Dictionary: normalised original sentence -> position. Gives instant exact-match lookup.
    exact_lookup: Dict[str, int] = {}
    for idx, sent in enumerate(original):
        exact_lookup.setdefault(sent.normalized, idx)
    # For each suspected sentence, the position of the most similar original sentence.
    best_idx = sim.argmax(axis=1)

    matches: List[SentenceMatch] = []
    for i, s in enumerate(suspect):
        # Exact match is decided by text equality, not by the AI score.
        if s.normalized in exact_lookup:
            j, label = exact_lookup[s.normalized], LABEL_EXACT
        else:
            j = int(best_idx[i])
            label = classify(float(sim[i, j]), settings)
        o = original[j]
        matches.append(SentenceMatch(
            suspect_number=s.number, suspect_text=s.text,
            original_number=o.number, original_text=o.text,
            cosine=float(sim[i, j]),
            lexical_overlap=lexical_overlap(s.normalized, o.normalized),
            label=label,
        ))
    return matches


# Sliding windows of consecutive sentences, e.g. (0,3), (1,4), (2,5) ...
def _windows(n: int, size: int) -> List[Tuple[int, int]]:
    size = min(size, n)
    return [(i, i + size) for i in range(n - size + 1)] if size >= 2 else []


# Passage-level check: compares blocks of sentences, which catches ideas that are
# reworded across several sentences.
def find_passage_matches(original: List[Sentence], suspect: List[Sentence],
                         embedder: Embedder, settings: Settings) -> List[PassageMatch]:
    """Compare overlapping windows of consecutive sentences to find similar passages.

    Returns non-overlapping suspect passages, best score first.
    """
    if settings.window_size < 2:
        return []
    o_win = _windows(len(original), settings.window_size)
    s_win = _windows(len(suspect), settings.window_size)
    if not o_win or not s_win:
        return []

    # Join each window's sentences into one block of text, then embed the blocks.
    o_text = [" ".join(s.text for s in original[a:b]) for a, b in o_win]
    s_text = [" ".join(s.text for s in suspect[a:b]) for a, b in s_win]
    sim = cosine_matrix(embedder.encode(s_text), embedder.encode(o_text))
    best = sim.argmax(axis=1)

    # Keep only windows that are similar enough, best score first.
    candidates = [(float(sim[i, best[i]]), i, int(best[i])) for i in range(len(s_win))
                  if sim[i, best[i]] >= settings.passage_threshold]
    candidates.sort(reverse=True)

    # Greedy selection: take the best window, then skip any later window that overlaps it.
    taken: List[Tuple[int, int]] = []
    passages: List[PassageMatch] = []
    for score, i, j in candidates:
        sa, sb = s_win[i]
        if any(sa < tb and ta < sb for ta, tb in taken):
            continue
        taken.append((sa, sb))
        oa, ob = o_win[j]
        passages.append(PassageMatch(
            suspect_start=suspect[sa].number, suspect_end=suspect[sb - 1].number,
            original_start=original[oa].number, original_end=original[ob - 1].number,
            suspect_text=s_text[i], original_text=o_text[j], cosine=score,
        ))
    return passages
