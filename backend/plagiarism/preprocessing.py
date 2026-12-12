"""Text cleaning and sentence splitting."""
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import List

# Pre-compiled regular expressions (compiling once makes them faster):
# _WS         any run of whitespace
# _NON_ALNUM  anything that is not a lowercase letter or digit
# _REGEX_SPLIT  sentence boundary used only when NLTK's data is unavailable
_WS = re.compile(r"\s+")
_NON_ALNUM = re.compile(r"[^0-9a-z]+")
_REGEX_SPLIT = re.compile(r'(?<=[.!?])["\')\]]*\s+(?=["\'(\[]*[A-Z0-9])')


# One cleaned sentence. 'frozen' means it cannot be modified after it is created.
@dataclass(frozen=True)
class Sentence:
    number: int       # 1-based position among the *kept* sentences
    text: str         # cleaned sentence text (what is embedded and shown)
    normalized: str   # lowercase, punctuation-free text used for exact matching


# Make text consistent: curly quotes -> straight quotes, non-breaking spaces -> spaces, etc.
def clean_text(text: str) -> str:
    """Normalise whitespace and common typographic characters."""
    replacements = {
        "\u00a0": " ", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
        "\u2013": "-", "\u2014": "-", "\u2026": "...",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return _WS.sub(" ", text).strip()


# Aggressive clean-up used ONLY to decide whether two sentences are identical.
def normalize_for_match(text: str) -> str:
    """Lowercase, drop punctuation, collapse spaces (for exact-match comparison)."""
    return _WS.sub(" ", _NON_ALNUM.sub(" ", text.lower())).strip()


# lru_cache remembers the result, so this NLTK set-up runs only once per session.
@lru_cache(maxsize=1)
def _nltk_tokenizer():
    """Return nltk.sent_tokenize if its data is available (tries a one-time download)."""
    try:
        import nltk
    except ImportError:
        return None
    # Try twice: the first failure triggers a one-time download of NLTK's sentence data.
    for attempt in range(2):
        try:
            nltk.sent_tokenize("Test one. Test two.")
            return nltk.sent_tokenize
        except LookupError:
            if attempt == 0:
                try:
                    nltk.download("punkt_tab", quiet=True)
                    nltk.download("punkt", quiet=True)
                except Exception:
                    return None
        except Exception:
            return None
    return None


# Split one paragraph into sentences (NLTK if available, otherwise the regex).
def _split_paragraph(paragraph: str) -> List[str]:
    tokenizer = _nltk_tokenizer()
    if tokenizer is not None:
        try:
            return tokenizer(paragraph)
        except Exception:
            pass
    return _REGEX_SPLIT.split(paragraph)  # fallback when NLTK data is unavailable


# Split a whole document paragraph by paragraph so sentences never cross paragraph breaks.
def split_sentences(text: str) -> List[str]:
    """Split text into sentences, paragraph by paragraph."""
    sentences: List[str] = []
    for paragraph in text.split("\n"):
        paragraph = clean_text(paragraph)
        if paragraph:
            sentences.extend(clean_text(s) for s in _split_paragraph(paragraph))
    return [s for s in sentences if s]


# Full pre-processing: clean -> split -> drop tiny fragments -> number the sentences.
def prepare_sentences(text: str, min_words: int = 4) -> List[Sentence]:
    """Clean, split and filter text into numbered Sentence objects."""
    kept: List[Sentence] = []
    for raw in split_sentences(text):
        normalized = normalize_for_match(raw)
        # Skip very short fragments (headings, 'Yes.'). They match everything and add noise.
        if len(normalized.split()) >= min_words:
            kept.append(Sentence(number=len(kept) + 1, text=raw, normalized=normalized))
    return kept
