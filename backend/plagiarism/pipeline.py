"""End-to-end comparison pipeline."""
from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np

from .config import (LABEL_EXACT, LABEL_NONE, LABEL_PARAPHRASE, LABEL_SIMILAR, Settings,
                     VERDICT_NOT, VERDICT_PLAGIARIZED, VERDICT_POSSIBLE)
from .embeddings import Embedder
from .preprocessing import Sentence, prepare_sentences
from .similarity import (PassageMatch, SentenceMatch, cosine_matrix,
                         find_passage_matches, find_sentence_matches)


# Everything the screen, the CSV and the PDF need, bundled in one object.
@dataclass
class ComparisonResult:
    settings: Settings
    original_sentences: List[Sentence]
    suspect_sentences: List[Sentence]
    sentence_matches: List[SentenceMatch]
    passage_matches: List[PassageMatch]
    summary: Dict[str, object]


# Turn the plagiarism percentage into one of three verdicts. Cut-offs come from Settings.
def assess_verdict(pct: float, settings: Settings) -> str:
    """Turn the plagiarism percentage into a verdict. The cut-offs are adjustable
    heuristics (Settings.plagiarized_pct / review_pct), not a validated standard."""
    if pct >= settings.plagiarized_pct:
        return VERDICT_PLAGIARIZED
    if pct >= settings.review_pct:
        return VERDICT_POSSIBLE
    return VERDICT_NOT


# Compute the totals and percentages shown in the report.
def build_summary(matches: List[SentenceMatch], passages: List[PassageMatch],
                  n_original: int, doc_cosine: float,
                  settings: Settings) -> Dict[str, object]:
    n = len(matches)
    # Tiny helpers: count sentences with a label, and turn a count into a percentage.
    count = lambda label: sum(1 for m in matches if m.label == label)  # noqa: E731
    exact, para, sim, none = (count(LABEL_EXACT), count(LABEL_PARAPHRASE),
                              count(LABEL_SIMILAR), count(LABEL_NONE))
    pct = lambda x: round(100.0 * x / n, 1) if n else 0.0  # noqa: E731
    cosines = [m.cosine for m in matches]
    # 'Plagiarism percentage' = exact + paraphrased sentences.
    # (Semantically similar sentences are reported separately and not counted here.)
    pct_strong = pct(exact + para)
    return {
        "Original sentences analysed": n_original,
        "Suspect sentences analysed": n,
        "Exact matches": exact,
        "Paraphrased sentences": para,
        "Semantically similar sentences": sim,
        "Not flagged": none,
        "Exact matches (% of suspect sentences)": pct(exact),
        "Paraphrased (% of suspect sentences)": pct(para),
        "Semantically similar (% of suspect sentences)": pct(sim),
        "Plagiarism percentage": pct_strong,
        "Overall similarity percentage": pct(exact + para + sim),
        "Mean best-match cosine": round(float(np.mean(cosines)), 4) if cosines else 0.0,
        "Max best-match cosine": round(float(np.max(cosines)), 4) if cosines else 0.0,
        "Whole-document cosine": round(doc_cosine, 4),
        "Similar passages found": len(passages),
        "Verdict": assess_verdict(pct_strong, settings),
    }


# Main function: runs the whole pipeline and returns a ComparisonResult.
def compare_documents(original_text: str, suspect_text: str, embedder: Embedder,
                      settings: Optional[Settings] = None) -> ComparisonResult:
    settings = settings or Settings()
    settings.validate()

    # Steps 1-2: clean the text and split it into sentences.
    original = prepare_sentences(original_text, settings.min_words)
    suspect = prepare_sentences(suspect_text, settings.min_words)
    # Guard: stop with a clear message if a document has no usable sentences.
    if not original:
        raise ValueError("The original document has no usable sentences "
                         f"(sentences shorter than {settings.min_words} words are ignored).")
    if not suspect:
        raise ValueError("The suspected document has no usable sentences "
                         f"(sentences shorter than {settings.min_words} words are ignored).")

    # Step 3: turn every sentence into a vector (an 'embedding') using Sentence-BERT.
    o_emb = embedder.encode([s.text for s in original])
    s_emb = embedder.encode([s.text for s in suspect])

    # Step 4: compare sentence by sentence, then block by block (passages).
    sentence_matches = find_sentence_matches(original, suspect, o_emb, s_emb, settings)
    passage_matches = find_passage_matches(original, suspect, embedder, settings)
    # Whole-document similarity: compare the average vector of each document.
    doc_cosine = float(cosine_matrix(o_emb.mean(axis=0, keepdims=True),
                                     s_emb.mean(axis=0, keepdims=True))[0, 0])
    # Step 5: totals, percentages and the verdict.
    summary = build_summary(sentence_matches, passage_matches, len(original), doc_cosine,
                            settings)
    return ComparisonResult(settings, original, suspect, sentence_matches,
                            passage_matches, summary)
