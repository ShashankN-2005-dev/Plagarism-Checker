"""Tests for multi-format loading, PDF report and verdict logic."""
import io
import os
import tempfile
import unittest
import zipfile

import numpy as np

from plagiarism.config import (Settings, VERDICT_NOT, VERDICT_PLAGIARIZED, VERDICT_POSSIBLE)
from plagiarism.document_loader import DocumentLoadError, load_document
from plagiarism.pdf_report import build_pdf_report
from plagiarism.pipeline import assess_verdict, compare_documents
from tests.helpers import VectorLookupEmbedder

SENT = "The quick brown fox jumps over the lazy dog today."


class TestLoaders(unittest.TestCase):
    def check(self, name, data):
        text = load_document(io.BytesIO(data), name)
        self.assertIn("quick brown fox", text)

    def test_txt_md_html_rtf(self):
        self.check("a.txt", SENT.encode())
        self.check("a.md", ("# Title\n\n" + SENT).encode())
        self.check("a.txt", SENT.encode("utf-16"))
        self.check("a.html", f"<html><head><style>x{{}}</style></head><body><p>{SENT}</p>"
                             "<script>var a=1;</script></body></html>".encode())
        self.check("a.rtf", ("{\\rtf1\\ansi " + SENT + "}").encode())

    def test_html_skips_scripts(self):
        text = load_document(io.BytesIO(b"<p>Hello there friend.</p><script>evil()</script>"), "a.html")
        self.assertNotIn("evil", text)

    def test_docx_pptx_pdf_odt(self):
        from docx import Document
        from pptx import Presentation
        from reportlab.pdfgen import canvas

        b = io.BytesIO(); d = Document(); d.add_paragraph(SENT); d.save(b)
        self.check("a.docx", b.getvalue())

        b = io.BytesIO(); prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[5]); slide.shapes.title.text = SENT
        prs.save(b); self.check("a.pptx", b.getvalue())

        b = io.BytesIO(); c = canvas.Canvas(b); c.drawString(72, 700, "The quick brown fox jumps")
        c.drawString(72, 685, "over the lazy dog today."); c.save()
        self.check("a.pdf", b.getvalue())   # also checks hard-wrapped lines are re-joined

        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("content.xml",
                       '<?xml version="1.0"?><o:document-content xmlns:o="urn:o" xmlns:t="urn:t">'
                       f"<o:body><o:text><t:p>{SENT}</t:p></o:text></o:body></o:document-content>")
        self.check("a.odt", b.getvalue())

    def test_errors(self):
        for name, data in [("a.doc", b"x"), ("a.xyz", b"x"), ("a.txt", b"   \n"),
                           ("a.pdf", b"not a pdf"), ("a.docx", b"not docx"), ("a.pptx", b"nope"),
                           ("a.odt", b"nope")]:
            with self.assertRaises(DocumentLoadError, msg=name):
                load_document(io.BytesIO(data), name)

    def test_path_input(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.txt")
            with open(p, "w") as fh:
                fh.write(SENT)
            self.assertIn("quick", load_document(p))


class TestVerdictAndPdf(unittest.TestCase):
    def test_verdict_levels(self):
        s = Settings()
        self.assertEqual(assess_verdict(40.0, s), VERDICT_PLAGIARIZED)
        self.assertEqual(assess_verdict(39.9, s), VERDICT_POSSIBLE)
        self.assertEqual(assess_verdict(15.0, s), VERDICT_POSSIBLE)
        self.assertEqual(assess_verdict(14.9, s), VERDICT_NOT)
        with self.assertRaises(ValueError):
            Settings(review_pct=50, plagiarized_pct=20).validate()

    def _result(self, suspect_sentences):
        o = ["Alpha original sentence number one here.", "Bravo original sentence number two here."]
        emb = VectorLookupEmbedder({o[0]: [1, 0, 0], o[1]: [0, 1, 0],
                                    "Totally unrelated gardening sentence appears here.": [0, 0, 1]})
        return compare_documents(" ".join(o), " ".join(suspect_sentences), emb, Settings(window_size=0))

    def test_percentage_and_verdict(self):
        copied = "Alpha original sentence number one here."
        other = "Totally unrelated gardening sentence appears here."
        r = self._result([copied, other, other, other])        # 1 of 4 exact = 25%
        self.assertEqual(r.summary["Plagiarism percentage"], 25.0)
        self.assertEqual(r.summary["Verdict"], VERDICT_POSSIBLE)
        r = self._result([other] * 4)
        self.assertEqual((r.summary["Plagiarism percentage"], r.summary["Verdict"]), (0.0, VERDICT_NOT))
        r = self._result([copied, "Bravo original sentence number two here."])
        self.assertEqual((r.summary["Plagiarism percentage"], r.summary["Verdict"]), (100.0, VERDICT_PLAGIARIZED))

    def test_pdf_is_valid(self):
        from pypdf import PdfReader
        r = self._result(["Alpha original sentence number one here.",
                          "Totally unrelated gardening sentence appears here. <b>&</b>"])
        data = build_pdf_report(r, "orig & co.docx", "<susp>.pdf")
        self.assertTrue(data.startswith(b"%PDF"))
        text = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)
        self.assertIn("FINAL RESULT", text)
        self.assertIn("50.0%", text)


if __name__ == "__main__":
    unittest.main()
