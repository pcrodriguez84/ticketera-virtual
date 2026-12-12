"""Encoder CPU: el proceso de servicio solo lee el snapshot precargado."""

from app.ports import Vector

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
DIMENSION = 384


class SentenceEncoder:
    def __init__(self, cache_dir: str | None = None):
        from huggingface_hub import snapshot_download
        from sentence_transformers import SentenceTransformer

        local_path = snapshot_download(
            MODEL, revision=REVISION, cache_dir=cache_dir, local_files_only=True
        )
        self._model = SentenceTransformer(
            local_path,
            device="cpu",
            local_files_only=True,
            model_kwargs={"use_safetensors": True},
        )
        if self._model.get_sentence_embedding_dimension() != DIMENSION:
            raise ValueError("Dimensión inesperada del modelo local")

    def encode(self, text: str) -> Vector:
        return tuple(self._model.encode(text, normalize_embeddings=True).tolist())
