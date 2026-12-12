"""Central configuration: model name, labels and default thresholds."""
from dataclasses import dataclass

# Hugging Face name of the Sentence-BERT model. It is downloaded on first run (~90 MB)
# and cached on your computer afterwards.
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

# Labels for each sentence classification. Defined once so every file uses identical text.
LABEL_EXACT = "Exact match"
LABEL_PARAPHRASE = "Paraphrased"
LABEL_SIMILAR = "Semantically similar"
LABEL_NONE = "Not flagged"
LABEL_PASSAGE = "Similar passage"

# Labels that count as 'flagged' (everything except 'Not flagged').
FLAG_LABELS = (LABEL_EXACT, LABEL_PARAPHRASE, LABEL_SIMILAR)

# Verdict names shown to the user at the end of the report.
VERDICT_PLAGIARIZED = "Plagiarized"
VERDICT_POSSIBLE = "Possibly plagiarized"
VERDICT_NOT = "Not plagiarized"
# (text colour, background colour) for each verdict
VERDICT_COLORS = {VERDICT_PLAGIARIZED: ("#b91c1c", "#fee2e2"),
                  VERDICT_POSSIBLE: ("#b45309", "#fef3c7"),
                  VERDICT_NOT: ("#166534", "#dcfce7")}

# Shown in the app, the CSV and the PDF so a similarity score is never mistaken for proof.
DISCLAIMER = (
    "Similarity scores show that two pieces of text are alike in wording or meaning. "
    "They are **not proof of plagiarism**: common phrases, shared sources, quotations, "
    "definitions and topic overlap all raise scores. Thresholds are heuristics, not "
    "calibrated cut-offs. A person must review every flagged item before drawing conclusions."
)


# A dataclass is a simple container. The app builds one Settings object from the sidebar sliders.
@dataclass
class Settings:
    """Tunable parameters. Cosine thresholds are heuristics, adjust to your documents."""

    paraphrase_threshold: float = 0.80   # cosine >= this (and not exact) -> Paraphrased
    similar_threshold: float = 0.60      # cosine >= this -> Semantically similar
    passage_threshold: float = 0.70      # cosine of sentence-window embeddings
    min_words: int = 4                   # ignore sentences shorter than this
    window_size: int = 3                 # sentences per passage window (0/1 disables)
    plagiarized_pct: float = 40.0        # plagiarism % >= this -> verdict "Plagiarized"
    review_pct: float = 15.0             # plagiarism % >= this -> "Possibly plagiarized"

    # Called before every comparison to reject impossible combinations of settings.
    def validate(self) -> None:
        if not (0.0 <= self.similar_threshold <= self.paraphrase_threshold <= 1.0):
            raise ValueError("Require 0 <= similar threshold <= paraphrase threshold <= 1.")
        if not (0.0 <= self.passage_threshold <= 1.0):
            raise ValueError("Passage threshold must be between 0 and 1.")
        if not (0.0 <= self.review_pct <= self.plagiarized_pct <= 100.0):
            raise ValueError("Require 0 <= review % <= plagiarized % <= 100.")
        if self.min_words < 1:
            raise ValueError("Minimum words must be at least 1.")
