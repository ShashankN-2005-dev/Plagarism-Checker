"""Run from the project root:  python -m unittest discover -s tests -t . -v"""
import io
import os
import tempfile
import unittest

import numpy as np

from plagiarism.config import (LABEL_EXACT, LABEL_NONE, LABEL_PARAPHRASE, LABEL_SIMILAR, Settings)
from plagiarism.document_loader import DocumentLoadError, load_docx_text
from plagiarism.pipeline import compare_documents
from plagiarism.preprocessing import (_REGEX_SPLIT, normalize_for_match, prepare_sentences,
                                      split_sentences)
from plagiarism.report import full_report_csv, sentence_csv, _safe
from plagiarism.similarity import classify, cosine_matrix
from tests.helpers import TfidfStandIn, VectorLookupEmbedder

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestPreprocessing(unittest.TestCase):
    def test_split_and_min_words(self):
        text = "First sentence is here. Short one.\nSecond paragraph sentence is longer. Yes!"
        sents = prepare_sentences(text, min_words=4)
        self.assertEqual([s.text for s in sents],
                         ["First sentence is here.", "Second paragraph sentence is longer."])
        self.assertEqual([s.number for s in sents], [1, 2])

    def test_regex_fallback_splits(self):
        parts = _REGEX_SPLIT.split("This is one. This is two! Is this three? Yes it is.")
        self.assertEqual(len(parts), 4)

    def test_normalize(self):
        self.assertEqual(normalize_for_match("  Hello,   WORLD!! "), "hello world")


class TestSimilarity(unittest.TestCase):
    def test_cosine_values(self):
        a = np.array([[1.0, 0.0]])
        b = np.array([[1.0, 0.0], [0.0, 1.0], [1.0, 1.0]])
        np.testing.assert_allclose(cosine_matrix(a, b)[0], [1.0, 0.0, 0.7071], atol=1e-3)

    def test_zero_vector_safe(self):
        self.assertEqual(cosine_matrix(np.zeros((1, 3)), np.ones((1, 3)))[0, 0], 0.0)

    def test_classify_boundaries(self):
        s = Settings()
        self.assertEqual(classify(0.80, s), LABEL_PARAPHRASE)
        self.assertEqual(classify(0.7999, s), LABEL_SIMILAR)
        self.assertEqual(classify(0.60, s), LABEL_SIMILAR)
        self.assertEqual(classify(0.5999, s), LABEL_NONE)


class TestClassificationWithKnownVectors(unittest.TestCase):
    """Vectors are constructed so the true cosines are known (0.9, 0.7, 0)."""

    def setUp(self):
        self.o1 = "Alpha original sentence number one here."
        self.o2 = "Bravo original sentence number two here."
        self.o3 = "Charlie original sentence number three here."
        self.s_exact = "alpha ORIGINAL sentence number one here"      # differs only by case/punct
        self.s_para = "Suspect paraphrase of alpha sentence one."
        self.s_sim = "Suspect loosely related to bravo sentence two."
        self.s_none = "Suspect unrelated sentence about something else."
        r = lambda c: float(np.sqrt(1 - c * c))  # noqa: E731
        self.embedder = VectorLookupEmbedder({
            self.o1: [1, 0, 0, 0], self.o2: [0, 1, 0, 0], self.o3: [0, 0, 1, 0],
            self.s_exact: [1, 0, 0, 0],
            self.s_para: [0.9, 0, 0, r(0.9)],
            self.s_sim: [0, 0.7, 0, r(0.7)],
            self.s_none: [0, 0, 0, 1],
        })

    def test_labels(self):
        orig = " ".join([self.o1, self.o2, self.o3])
        susp = " ".join([self.s_exact + ".", self.s_para, self.s_sim, self.s_none])
        res = compare_documents(orig, susp, self.embedder, Settings(window_size=0))
        labels = [m.label for m in res.sentence_matches]
        self.assertEqual(labels, [LABEL_EXACT, LABEL_PARAPHRASE, LABEL_SIMILAR, LABEL_NONE])
        self.assertAlmostEqual(res.sentence_matches[1].cosine, 0.9, places=3)
        self.assertAlmostEqual(res.sentence_matches[2].cosine, 0.7, places=3)
        self.assertEqual(res.sentence_matches[1].original_number, 1)
        self.assertEqual(res.sentence_matches[2].original_number, 2)
        self.assertEqual(res.summary["Exact matches"], 1)
        self.assertEqual(res.summary["Not flagged"], 1)

    def test_threshold_change_changes_label(self):
        orig = " ".join([self.o1, self.o2, self.o3])
        res = compare_documents(orig, self.s_para, self.embedder,
                                Settings(paraphrase_threshold=0.95, window_size=0))
        self.assertEqual(res.sentence_matches[0].label, LABEL_SIMILAR)

    def test_passages_non_overlapping(self):
        orig = " ".join([self.o1, self.o2, self.o3])
        susp = " ".join([self.s_exact + ".", self.s_para, self.s_sim])
        res = compare_documents(orig, susp, self.embedder,
                                Settings(window_size=3, passage_threshold=0.5))
        self.assertGreaterEqual(len(res.passage_matches), 1)
        spans = [(p.suspect_start, p.suspect_end) for p in res.passage_matches]
        for i, a in enumerate(spans):
            for b in spans[i + 1:]:
                self.assertFalse(a[0] <= b[1] and b[0] <= a[1])

    def test_invalid_settings_and_empty_docs(self):
        with self.assertRaises(ValueError):
            compare_documents("x", "y", self.embedder, Settings(similar_threshold=0.9,
                                                                paraphrase_threshold=0.5))
        with self.assertRaises(ValueError):
            compare_documents("too short", self.o1, self.embedder)


class TestDocxAndReport(unittest.TestCase):
    def test_bad_file_raises(self):
        with self.assertRaises(DocumentLoadError):
            load_docx_text(io.BytesIO(b"not a docx"))

    def test_sample_docs_end_to_end_with_standin(self):
        """Wiring check only: TF-IDF stand-in, not Sentence-BERT."""
        orig = load_docx_text(os.path.join(ROOT, "samples", "original_sample.docx"))
        susp = load_docx_text(os.path.join(ROOT, "samples", "suspect_sample.docx"))
        corpus = [s.text for s in prepare_sentences(orig) + prepare_sentences(susp)]
        res = compare_documents(orig, susp, TfidfStandIn(corpus), Settings())
        self.assertEqual(res.summary["Exact matches"], 2)  # the two copied sentences
        self.assertEqual(len(res.sentence_matches), len(res.suspect_sentences))
        csv = full_report_csv(res).decode("utf-8-sig")
        for section in ("SETTINGS", "SUMMARY", "SENTENCE MATCHES", "SIMILAR PASSAGES", "not proof"):
            self.assertIn(section, csv)
        self.assertIn("Cosine similarity", sentence_csv(res).decode("utf-8-sig"))

    def test_csv_formula_injection_guard(self):
        self.assertEqual(_safe("=SUM(A1)"), "'=SUM(A1)")
        self.assertEqual(_safe("normal"), "normal")


if __name__ == "__main__":
    unittest.main()
