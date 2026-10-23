"""Real multilingual semantic embeddings, computed on the user's computer.

First use downloads a model from Hugging Face. Nothing is sent to OpenAI.
A keyword hashing vector (HashEmbeddings) is reserved for smoke tests.
"""
from __future__ import annotations
from functools import lru_cache


@lru_cache(maxsize=3)
def _model(name):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise RuntimeError('로컬 의미 임베딩 패키지가 없습니다. pip install -r requirements.txt 를 실행하세요.') from exc
    return SentenceTransformer(name, device='cpu')


class LocalSemanticEmbeddings:
    def __init__(self, model_name: str):
        self.model_name = model_name

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            vectors = _model(self.model_name).encode(
                texts, batch_size=16, show_progress_bar=False, normalize_embeddings=True)
            return vectors.tolist()
        except Exception as exc:
            raise RuntimeError('로컬 임베딩 모델을 불러오거나 실행하지 못했습니다. 최초 실행 시 모델 다운로드가 필요합니다.') from exc

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]
