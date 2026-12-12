"""Test-only embedders. These are NOT Sentence-BERT and are never used by the app."""
import numpy as np


class VectorLookupEmbedder:
    """Returns hand-built vectors for known sentences so classification logic can be
    tested with exact, known cosine values. Windows = sum of contained sentence vectors."""

    def __init__(self, vectors):
        self.vectors = vectors
        self.dim = len(next(iter(vectors.values())))

    def encode(self, texts):
        out = []
        for t in texts:
            v = np.zeros(self.dim)
            for key, vec in self.vectors.items():
                if key in t:
                    v = v + np.array(vec, dtype=float)
            n = np.linalg.norm(v)
            out.append(v / n if n else v)
        return np.array(out)


class TfidfStandIn:
    """Character n-gram TF-IDF vectors. Only checks that the pipeline is wired
    end to end; it cannot recognise paraphrases, so it says nothing about SBERT quality."""

    def __init__(self, corpus):
        from sklearn.feature_extraction.text import TfidfVectorizer
        self.vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5)).fit(corpus)

    def encode(self, texts):
        if not texts:
            return np.zeros((0, 1))
        return self.vec.transform(texts).toarray()


class HashingStandIn:
    """Stateless character n-gram embedder for server tests (works for any uploaded text).
    Like TfidfStandIn it only checks wiring and is NOT Sentence-BERT."""

    def __init__(self, n_features=4096):
        from sklearn.feature_extraction.text import HashingVectorizer
        self.vec = HashingVectorizer(analyzer="char_wb", ngram_range=(3, 5), n_features=n_features,
                                     alternate_sign=False, norm="l2")
        self.n_features = n_features

    def encode(self, texts):
        if not texts:
            return np.zeros((0, self.n_features))
        return self.vec.transform(texts).toarray()
