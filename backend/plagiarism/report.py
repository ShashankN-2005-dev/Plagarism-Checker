"""Tables and CSV export."""
import io

import pandas as pd

from .config import DISCLAIMER, LABEL_PASSAGE
from .pipeline import ComparisonResult


def _safe(value):
    """Prevent spreadsheet formula injection when a CSV is opened in Excel."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


# Table with one row per suspected sentence. Used on screen and in the CSV.
def sentence_matches_df(result: ComparisonResult) -> pd.DataFrame:
    rows = [{
        "Suspect sentence #": m.suspect_number,
        "Suspect sentence": m.suspect_text,
        "Best-match original #": m.original_number,
        "Best-match original sentence": m.original_text,
        "Cosine similarity": round(m.cosine, 4),
        "Word overlap (Jaccard)": round(m.lexical_overlap, 4),
        "Classification": m.label,
    } for m in result.sentence_matches]
    return pd.DataFrame(rows)


# Table of similar multi-sentence passages (columns fixed so it is valid even when empty).
def passage_matches_df(result: ComparisonResult) -> pd.DataFrame:
    cols = ["Suspect sentences", "Original sentences", "Suspect passage",
            "Original passage", "Cosine similarity", "Classification"]
    rows = [{
        "Suspect sentences": f"{p.suspect_start}-{p.suspect_end}",
        "Original sentences": f"{p.original_start}-{p.original_end}",
        "Suspect passage": p.suspect_text,
        "Original passage": p.original_text,
        "Cosine similarity": round(p.cosine, 4),
        "Classification": LABEL_PASSAGE,
    } for p in result.passage_matches]
    return pd.DataFrame(rows, columns=cols)


# Two-column table (Metric, Value) of all summary numbers.
def summary_df(result: ComparisonResult) -> pd.DataFrame:
    return pd.DataFrame({"Metric": list(result.summary.keys()),
                         "Value": [str(v) for v in result.summary.values()]})


# Apply the spreadsheet-safety fix to every cell of a table.
def _clean(df: pd.DataFrame) -> pd.DataFrame:
    return df.map(_safe)


def sentence_csv(result: ComparisonResult) -> bytes:
    return _clean(sentence_matches_df(result)).to_csv(index=False).encode("utf-8-sig")


# One CSV containing: disclaimer, settings, summary, sentence matches, passages.
def full_report_csv(result: ComparisonResult) -> bytes:
    """One CSV with: disclaimer, settings, summary, sentence matches, passage matches."""
    s = result.settings
    # Write everything into one in-memory text buffer, in labelled sections.
    buf = io.StringIO()
    buf.write("AI-Based Semantic Plagiarism Checker - comparison report\n")
    pd.DataFrame({"NOTE": [DISCLAIMER.replace("**", "")]}).to_csv(buf, index=False)
    buf.write("\nSETTINGS\n")
    pd.DataFrame({"Setting": ["Paraphrase threshold", "Similar threshold", "Passage threshold",
                              "Minimum words", "Window size (sentences)"],
                  "Value": [s.paraphrase_threshold, s.similar_threshold, s.passage_threshold,
                            s.min_words, s.window_size]}).to_csv(buf, index=False)
    buf.write("\nSUMMARY\n")
    summary_df(result).to_csv(buf, index=False)
    buf.write("\nSENTENCE MATCHES\n")
    _clean(sentence_matches_df(result)).to_csv(buf, index=False)
    buf.write("\nSIMILAR PASSAGES\n")
    _clean(passage_matches_df(result)).to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8-sig")


# ------------------------------------------------------------------ plain-language text
from typing import List  # noqa: E402

from .config import (VERDICT_NOT, VERDICT_PLAGIARIZED, VERDICT_POSSIBLE)  # noqa: E402

# Plain-English definitions shown in the app's 'How to read this' tab and in the PDF.
GLOSSARY = [
    ("Exact match", "The sentence appears in the original word for word (ignoring capital letters, "
                    "punctuation and spacing)."),
    ("Paraphrased", "The sentence says almost the same thing as a sentence in the original, but in "
                    "different words. Decided by a high cosine similarity score."),
    ("Semantically similar", "The sentence is related in meaning to a sentence in the original, but not "
                             "close enough to call a paraphrase. Often just the same topic."),
    ("Cosine similarity", "A score from 0 to 1 for how close two sentences are in meaning "
                          "(1 = identical meaning, 0 = unrelated)."),
    ("Plagiarism percentage", "Exact matches + paraphrased sentences, as a share of all sentences "
                              "in the suspected document."),
    ("Similar passage", "A block of several consecutive sentences that is close in meaning to a block "
                        "in the original."),
]


# One paragraph explaining the verdict in everyday language.
def verdict_explanation(result: ComparisonResult) -> str:
    s, st = result.summary, result.settings
    pct, verdict = s["Plagiarism percentage"], s["Verdict"]
    if verdict == VERDICT_PLAGIARIZED:
        return (f"{pct}% of the suspected document is copied or reworded from the original, which is at "
                f"or above the {st.plagiarized_pct:g}% level used for this verdict. A large part of the "
                "document closely follows the original.")
    if verdict == VERDICT_POSSIBLE:
        return (f"{pct}% of the suspected document is copied or reworded from the original. That is "
                f"between {st.review_pct:g}% and {st.plagiarized_pct:g}%, so some content overlaps but "
                "not enough for a clear call. Read the highlighted sentences to decide.")
    return (f"Only {pct}% of the suspected document is copied or reworded from the original, below the "
            f"{st.review_pct:g}% review level. The two documents are mostly different.")


# A few short sentences that describe the result without jargon.
def plain_language_summary(result: ComparisonResult, original_name: str = "the original",
                           suspect_name: str = "the suspected document") -> List[str]:
    s = result.summary
    n, n_o = s["Suspect sentences analysed"], s["Original sentences analysed"]
    lines = [
        f"We compared {n} sentences from {suspect_name} with {n_o} sentences from {original_name}.",
        (f"{s['Exact matches']} sentence(s) ({s['Exact matches (% of suspect sentences)']}%) are copied "
         f"word for word. {s['Paraphrased sentences']} ({s['Paraphrased (% of suspect sentences)']}%) "
         f"say the same thing in different words. {s['Semantically similar sentences']} "
         f"({s['Semantically similar (% of suspect sentences)']}%) are only loosely related in meaning."),
    ]
    n_p = s["Similar passages found"]
    if result.settings.window_size >= 2:
        lines.append(f"We also found {n_p} longer passage(s) of {result.settings.window_size} sentences "
                     "whose meaning closely follows a passage in the original."
                     if n_p else "No longer passages closely followed a passage in the original.")
    lines.append(verdict_explanation(result))
    return lines


# Suggested actions for the reader, depending on the verdict.
def next_steps(verdict: str) -> List[str]:
    if verdict == VERDICT_PLAGIARIZED:
        return ["Read every flagged sentence next to its matching original sentence.",
                "Check whether the matches are quoted and cited, or come from a shared source.",
                "If the copying is not explained, treat it according to your institution's policy."]
    if verdict == VERDICT_POSSIBLE:
        return ["Read the flagged sentences and judge each one yourself.",
                "Look for quotations, common phrases, or standard definitions that explain the overlap.",
                "Ask the author about the flagged parts if you are still unsure."]
    return ["No action is needed from the numbers alone.",
            "If you still have doubts, skim the 'semantically similar' sentences."]
