"""Optional Elasticsearch integration: DART full-text indices and RAG query logs.

Everything here is opt-in. If ES_URL is not set, nothing is sent anywhere, and a
logging failure never breaks the Streamlit app.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone

import requests

LOG_INDEX_DEFAULT = 'dart-rag-logs'
_log = logging.getLogger(__name__)


def es_url() -> str:
    return os.getenv('ES_URL', '').strip().rstrip('/')


def log_index() -> str:
    return os.getenv('ES_LOG_INDEX', LOG_INDEX_DEFAULT).strip() or LOG_INDEX_DEFAULT


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


# --------------------------------------------------------------------------- #
# Query logging (monitoring)
# --------------------------------------------------------------------------- #
LOG_MAPPING = {
    'settings': {'number_of_shards': 1, 'number_of_replicas': 0},
    'mappings': {
        'properties': {
            '@timestamp': {'type': 'date'},
            'kind': {'type': 'keyword'},            # chat | report
            'corp_code': {'type': 'keyword'},
            'corp_name': {'type': 'keyword'},
            'question': {'type': 'text', 'fields': {'raw': {'type': 'keyword', 'ignore_above': 512}}},
            'status': {'type': 'keyword'},          # ok | error
            'error_type': {'type': 'keyword'},
            'latency_ms': {'type': 'float'},
            'retrieve_ms': {'type': 'float'},
            'generate_ms': {'type': 'float'},
            'evidence_count': {'type': 'integer'},
            'citation_count': {'type': 'integer'},
            'grounded': {'type': 'boolean'},        # answer cites at least one evidence
            'refused': {'type': 'boolean'},         # no evidence -> "확인되지 않습니다"
            'cached_collection': {'type': 'boolean'},
            'chat_model': {'type': 'keyword'},
            'embed_provider': {'type': 'keyword'},
            'answer_chars': {'type': 'integer'},
        }
    }
}


def build_log_event(*, kind, corp_code, corp_name, question, state, error_type,
                    latency_ms, chat_model, embed_provider) -> dict:
    state = state or {}
    evidence = state.get('evidence') or []
    citations = state.get('citations') or []
    answer = state.get('answer') or ''
    return {
        '@timestamp': now_iso(),
        'kind': kind,
        'corp_code': corp_code,
        'corp_name': corp_name,
        'question': question,
        'status': 'error' if error_type else 'ok',
        'error_type': error_type,
        'latency_ms': round(latency_ms, 1),
        'retrieve_ms': state.get('retrieve_ms'),
        'generate_ms': state.get('generate_ms'),
        'evidence_count': len(evidence),
        'citation_count': len(citations),
        'grounded': bool(citations),
        'refused': not error_type and not evidence,
        'cached_collection': state.get('cached_collection'),
        'chat_model': chat_model,
        'embed_provider': embed_provider,
        'answer_chars': len(answer),
    }


def _post_log(url: str, index: str, event: dict, timeout: float) -> bool:
    try:
        r = requests.post(f'{url}/{index}/_doc', json=event, timeout=timeout)
        r.raise_for_status()
        return True
    except requests.RequestException as exc:
        _log.warning('Elasticsearch query log skipped: %s', type(exc).__name__)
        return False


def log_query(event: dict, *, background: bool = True, timeout: float = 2.0) -> bool:
    """Send one RAG query event. Returns False when logging is disabled."""
    url = es_url()
    if not url:
        return False
    if background:
        threading.Thread(target=_post_log, args=(url, log_index(), event, timeout),
                         daemon=True).start()
        return True
    return _post_log(url, log_index(), event, timeout)


# --------------------------------------------------------------------------- #
# Small REST helpers used by scripts/index_es.py
# --------------------------------------------------------------------------- #
class EsClient:
    def __init__(self, url: str, timeout: float = 60):
        self.url = url.rstrip('/')
        self.timeout = timeout
        self.session = requests.Session()

    def get(self, path: str, **kw):
        r = self.session.get(self.url + path, timeout=self.timeout, **kw)
        r.raise_for_status()
        return r.json() if r.content else None

    def exists(self, index: str) -> bool:
        return self.session.head(f'{self.url}/{index}', timeout=self.timeout).status_code == 200

    def delete_index(self, index: str):
        self.session.delete(f'{self.url}/{index}', timeout=self.timeout)

    def create_index(self, index: str, body: dict):
        r = self.session.put(f'{self.url}/{index}', json=body, timeout=self.timeout)
        if r.status_code >= 400:
            raise RuntimeError(f'{index} 인덱스 생성 실패: {r.text[:500]}')

    def has_plugin(self, name: str) -> bool:
        rows = self.get('/_cat/plugins?format=json') or []
        return any(p.get('component') == name for p in rows)

    def bulk(self, index: str, docs, *, id_field: str | None = None, batch: int = 300) -> int:
        """Index docs in batches; raises if Elasticsearch reports item errors."""
        sent, lines = 0, []

        def flush():
            nonlocal lines
            if not lines:
                return
            payload = ('\n'.join(lines) + '\n').encode('utf-8')
            r = self.session.post(f'{self.url}/_bulk?refresh=false', data=payload, timeout=self.timeout,
                                  headers={'Content-Type': 'application/x-ndjson'})
            r.raise_for_status()
            body = r.json()
            if body.get('errors'):
                first = next(i for i in body['items'] if 'error' in next(iter(i.values())))
                raise RuntimeError(f'{index} 색인 오류: {json.dumps(first, ensure_ascii=False)[:500]}')
            lines = []

        for doc in docs:
            action = {'index': {'_index': index}}
            if id_field:
                action['index']['_id'] = doc.pop(id_field)
            lines.append(json.dumps(action))
            lines.append(json.dumps(doc, ensure_ascii=False))
            sent += 1
            if sent % batch == 0:
                flush()
        flush()
        self.session.post(f'{self.url}/{index}/_refresh', timeout=self.timeout)
        return sent

    def count(self, index: str) -> int:
        return self.get(f'/{index}/_count')['count']
