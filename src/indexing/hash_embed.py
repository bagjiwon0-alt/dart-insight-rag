"""Local deterministic lexical test embedding. NOT a substitute for GMS or local semantic embeddings.
No API key required, suitable for pipeline smoke tests only."""
import hashlib
import math
import re


class HashEmbeddings:
    def __init__(self, dimension=384):
        self.dimension = dimension

    def embed_query(self, text: str):
        counts = [0.0] * self.dimension
        tokens = re.findall(r'[가-힣a-zA-Z0-9]+', text.lower())
        tokens += [text[i:i+3] for i in range(max(0, len(text)-2)) if not text[i:i+3].isspace()]
        for token in tokens:
            digest = hashlib.sha256(token.encode('utf-8')).digest()
            index = int.from_bytes(digest[:4], 'big') % self.dimension
            counts[index] += 1 if digest[4] % 2 else -1
        norm = math.sqrt(sum(x*x for x in counts)) or 1.0
        return [x/norm for x in counts]

    def embed_documents(self, texts: list[str]):
        return [self.embed_query(x) for x in texts]
