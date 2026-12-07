"""Elasticsearch query logging and indexing helpers (no running cluster needed)."""
from types import SimpleNamespace

import pytest

import src.rag.graph as graph
from src.config import Settings
from src.elastic import es
from scripts import index_es


class StubModel:
    def __init__(self, content):
        self.content = content

    def invoke(self, messages):
        return SimpleNamespace(content=self.content)


class StubRepo:
    def company(self, corp_code):
        return {'corp_name': '엔케이'}


class StubCollector:
    def plan(self, name, q):
        return [q]

    def collect(self, corp_code, name, q, queries):
        return [], True


def make_pipeline(monkeypatch, evidence, answer, sent):
    monkeypatch.setattr(graph, 'index_finance', lambda *a, **k: None)
    monkeypatch.setattr(graph, 'retrieve_evidence', lambda *a, **k: evidence)
    monkeypatch.setattr(graph, 'log_query', lambda event, **k: sent.append(event) or True)
    return graph.RagPipeline(StubRepo(), Settings(), None, None, StubModel(answer), StubCollector())


EVIDENCE = [{'number': 1, 'text': '매출액 1,301억 원', 'metadata': {'corp_name': '엔케이'}}]


def test_ask_logs_grounded_answer(monkeypatch):
    sent = []
    p = make_pipeline(monkeypatch, EVIDENCE, '매출액은 1,301억 원입니다 [근거 1]', sent)
    out = p.ask('00172228', '매출액은?')
    assert out['citations']
    (e,) = sent
    assert e['status'] == 'ok' and e['kind'] == 'chat' and e['corp_name'] == '엔케이'
    assert e['grounded'] is True and e['refused'] is False
    assert e['evidence_count'] == 1 and e['citation_count'] == 1
    assert e['latency_ms'] >= e['retrieve_ms'] >= 0 and e['generate_ms'] >= 0


def test_ask_logs_refusal_when_no_evidence(monkeypatch):
    sent = []
    p = make_pipeline(monkeypatch, [], 'unused', sent)
    p.ask('00172228', '없는 정보?', kind='report')
    (e,) = sent
    assert e['refused'] is True and e['grounded'] is False and e['kind'] == 'report'


def test_ask_logs_error_and_reraises(monkeypatch):
    sent = []
    p = make_pipeline(monkeypatch, EVIDENCE, '[근거 1]', sent)
    with pytest.raises(ValueError):
        p.ask('00172228', '   ')
    (e,) = sent
    assert e['status'] == 'error' and e['error_type'] == 'ValueError' and e['refused'] is False


def test_log_query_disabled_without_es_url(monkeypatch):
    monkeypatch.delenv('ES_URL', raising=False)
    assert es.log_query({'x': 1}, background=False) is False


def test_log_query_survives_unreachable_server(monkeypatch):
    monkeypatch.setenv('ES_URL', 'http://127.0.0.1:9')  # discard port: nothing listens
    assert es.log_query({'x': 1}, background=False, timeout=0.5) is False


def test_industry_and_company_metrics():
    assert index_es.industry_name('2612') == '전자부품·컴퓨터·통신장비'
    assert index_es.industry_name('') == '미분류'
    s = Settings()
    companies = index_es.load_companies(s.raw_dir)
    docs = list(index_es.iter_company_docs(s.raw_dir, companies, {}))
    assert len(docs) == 100
    nk = next(d for d in docs if d['corp_code'] == '00172228')
    assert nk['fs_div'] == 'CFS' and nk['revenue_2025'] == 130_102_265_815
    assert nk['revenue_2024'] == 110_936_560_917
    assert nk['revenue_growth_pct'] == pytest.approx(17.28, abs=0.01)
