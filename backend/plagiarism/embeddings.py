"""Sentence-BERT embeddings (all-MiniLM-L6-v2)."""
from typing import List, Protocol

import numpy as np

from .config import MODEL_NAME


# A Protocol describes what an embedder must look like: an encode() method that turns
# a list of texts into a 2-D numpy array. This lets tests plug in a simple fake embedder.
class Embedder(Protocol):
    """Anything with encode(list[str]) -> 2D numpy array can be used by the pipeline."""

    def encode(self, texts: List[str]) -> np.ndarray: ...


# The real embedder: wraps the Sentence-BERT model.
class SBERTEmbedder:
    """Thin wrapper around sentence_transformers.SentenceTransformer."""

    def __init__(self, model_name: str = MODEL_NAME, batch_size: int = 64):
        try:
            # Imported here (not at the top) so the app still opens if the library is missing,
            # and can show a helpful install message.
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "sentence-transformers is not installed. Run: pip install -r requirements.txt"
            ) from exc
        self.model_name = model_name
        self.batch_size = batch_size
        # The weights (~90 MB) are downloaded from Hugging Face on first use, then cached.
        self.model = SentenceTransformer(model_name)

    def encode(self, texts: List[str]) -> np.ndarray:
        # Empty input: return an empty array with the right number of columns instead of crashing.
        if not texts:
            return np.zeros((0, self.model.get_sentence_embedding_dimension()), dtype=np.float32)
        # normalize_embeddings=True makes every vector length 1, so cosine similarity
        # becomes a simple dot product. batch_size controls memory use on large documents.
        return self.model.encode(
            texts,
            batch_size=self.batch_size,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
