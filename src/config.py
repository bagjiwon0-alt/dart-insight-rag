"""SSAFY GMS and local semantic embedding configuration. Secrets are never logged."""
from dataclasses import dataclass
from pathlib import Path
import os

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
DEFAULT_GMS_BASE_URL = 'https://gms.ssafy.io/gmsapi/api.openai.com/v1'


def _number(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ValueError(f'{name}은 정수여야 합니다.') from exc


@dataclass(frozen=True)
class Settings:
    root: Path = ROOT
    raw_dir: Path = ROOT / 'data' / 'raw'
    sql_path: Path = ROOT / 'data' / 'processed' / 'sections.sqlite3'
    vector_path: Path = ROOT / 'data' / 'chroma'
    cache_path: Path = ROOT / 'data' / 'cache' / 'collection_cache.json'
    gms_key: str = os.getenv('GMS_KEY', '').strip()
    gms_base_url: str = os.getenv('GMS_BASE_URL', DEFAULT_GMS_BASE_URL).strip().rstrip('/')
    chat_model: str = os.getenv('GMS_CHAT_MODEL', 'gpt-4.1').strip()
    embed_provider: str = os.getenv('EMBEDDING_PROVIDER', 'local').strip().lower()
    local_embedding_model: str = os.getenv('LOCAL_EMBEDDING_MODEL', 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2').strip()
    gms_embedding_model: str = os.getenv('GMS_EMBEDDING_MODEL', 'text-embedding-3-small').strip()
    chunk_size: int = _number('CHUNK_SIZE', 1000)
    chunk_overlap: int = _number('CHUNK_OVERLAP', 200)
    top_k: int = _number('TOP_K', 6)
    candidate_count: int = _number('CANDIDATE_COUNT', 12)
    select_count: int = _number('SELECT_COUNT', 4)
    search_mode: str = os.getenv('SEARCH_MODE', 'similarity').strip().lower()

    def validate(self):
        if not 100 <= self.chunk_size <= 20000:
            raise ValueError('CHUNK_SIZE는 100~20000 사이여야 합니다.')
        if not 0 <= self.chunk_overlap < self.chunk_size:
            raise ValueError('CHUNK_OVERLAP은 CHUNK_SIZE보다 작아야 합니다.')
        if not 2 <= self.top_k <= 30:
            raise ValueError('TOP_K는 2~30 사이여야 합니다.')
        if self.embed_provider not in ('local', 'gms', 'hash'):
            raise ValueError('EMBEDDING_PROVIDER는 local, gms, hash 중 하나여야 합니다.')
        if self.search_mode not in ('similarity', 'mmr'):
            raise ValueError('SEARCH_MODE는 similarity 또는 mmr여야 합니다.')
        if not self.gms_base_url.startswith('https://'):
            raise ValueError('GMS_BASE_URL은 HTTPS 주소여야 합니다.')
        if 'api.openai.com' in self.gms_base_url and 'gms.ssafy.io' not in self.gms_base_url:
            raise ValueError('OpenAI 직접 연결 주소는 허용하지 않습니다. SSAFY GMS 주소를 사용하세요.')
        if self.embed_provider == 'gms' and not self.gms_key:
            raise RuntimeError('GMS 임베딩을 사용하려면 .env에 GMS_KEY가 필요합니다.')
        return self


def llm_available(settings: Settings) -> bool:
    return bool(settings.gms_key)
