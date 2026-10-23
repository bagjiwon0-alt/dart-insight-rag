"""LLM-structured query planning and shortlisting with transparent local cache.
The candidate source is the pre-collected report bundle, allowed by PDF p.13.
"""
import hashlib
import json
import re
from pathlib import Path
from src.data.section_index import search_sections, get_section
from src.prompts.templates import SEARCH_SYSTEM, SELECT_SYSTEM


def parse_llm_json(text: str, key: str) -> list[str]:
    """Defensive JSON parser; fail closed rather than accepting fabricated ids."""
    value = text.strip()
    if value.startswith('```'):
        value = re.sub(r'^```(?:json)?\s*|\s*```$', '', value).strip()
    try:
        obj = json.loads(value)
        raw = obj.get(key, [])
        if not isinstance(raw, list):
            return []
        return [str(v).strip() for v in raw if isinstance(v, str) and v.strip()][:20]
    except (ValueError, AttributeError, TypeError):
        return []


def _completion(model, system: str, human: str) -> str:
    msg = model.invoke([('system', system), ('human', human)])
    return msg.content if isinstance(msg.content, str) else str(msg.content)


class Collector:
    def __init__(self, settings, db_path: Path, model=None):
        self.s = settings
        self.db_path = db_path
        self.model = model
        self.cache_path = settings.cache_path

    def plan(self, name: str, question: str):
        if self.model is None:
            raise RuntimeError('검색어 추출 프롬프트 실행에는 GMS_KEY가 필요합니다.')
        text = _completion(self.model, SEARCH_SYSTEM, f'선택 기업: {name}\n사용자 질문: {question}')
        result = parse_llm_json(text, 'queries')
        # Mandatory company-specific search term, even if LLM malformed.
        return list(dict.fromkeys(result + [name + ' 사업보고서']))[:5]

    def _load_cache(self):
        if self.cache_path.exists():
            try:
                return json.loads(self.cache_path.read_text(encoding='utf-8'))
            except (ValueError, OSError):
                pass
        return {}

    def _save_cache(self, cache):
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(self.cache_path)

    def collect(self, corp_code: str, name: str, question: str, queries: list[str]):
        # Candidate document discovery is cached by normalized search terms;
        # relevance selection is cached separately by question.
        query_key = hashlib.sha256(json.dumps(
            [corp_code, sorted(set(queries))], ensure_ascii=False).encode()).hexdigest()
        select_key = hashlib.sha256(json.dumps(
            [corp_code, question.strip(), query_key], ensure_ascii=False).encode()).hexdigest()
        cache = self._load_cache()
        selections = cache.setdefault('selections', {})
        candidates_by_query = cache.setdefault('candidate_queries', {})
        if select_key in selections:
            docs = [get_section(self.db_path, doc_id) for doc_id in selections[select_key]]
            restored = [d for d in docs if d is not None and d['corp_code'] == corp_code]
            if restored:
                return restored, True
        if query_key in candidates_by_query:
            restored = [get_section(self.db_path, doc_id) for doc_id in candidates_by_query[query_key]]
            candidates = [d for d in restored if d is not None and d['corp_code'] == corp_code]
        else:
            candidates = []
        if not candidates:
            candidates = search_sections(self.db_path, corp_code,
                queries + [question], self.s.candidate_count)
            candidates_by_query[query_key] = [doc['id'] for doc in candidates]
            self._save_cache(cache)
        if not candidates:
            return [], False
        if self.model is None:
            raise RuntimeError('문서 후보 선별 프롬프트 실행에는 GMS_KEY가 필요합니다.')
        brief = [{'id': x['id'], 'title': x['section_title'],
                  'snippet': x['text'][:500]} for x in candidates]
        human = ('기업: '+name+'\n질문: '+question+'\n최대 '+str(self.s.select_count)+
                 '개 후보를 선택해라.\n후보(JSON): '+json.dumps(brief, ensure_ascii=False))
        output = _completion(self.model, SELECT_SYSTEM, human)
        selected_ids = set(parse_llm_json(output, 'selected_ids'))
        selected = [x for x in candidates if x['id'] in selected_ids][:self.s.select_count]
        # The selected company's own disclosure must never be discarded.
        if not selected:
            selected = [candidates[0]]
        selections[select_key] = [x['id'] for x in selected]
        self._save_cache(cache)
        return selected, False
