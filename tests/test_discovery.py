from pathlib import Path
import pytest
from src.config import Settings
from src.data.repository import DataRepository
from src.data.section_index import build_section_index, search_sections, get_section, find_companies_mentioning
from src.services.collector import parse_llm_json
from src.services.explore import parse_money_condition, explore
from src.indexing.hash_embed import HashEmbeddings


@pytest.fixture(scope='module')
def env(tmp_path_factory):
    s=Settings()
    repo=DataRepository(s.raw_dir)
    path=tmp_path_factory.mktemp('fts')/'source.sqlite3'
    assert build_section_index(s.raw_dir/'report_sections_100.jsonl',path)==3820
    return repo,path


def test_index_idempotence(env):
    _,path=env
    s=Settings()
    assert build_section_index(s.raw_dir/'report_sections_100.jsonl',path)==3820


def test_candidate_corp_filter(env):
    _, path=env
    hits=search_sections(path,'00172228',['매출액', '영업'],limit=8)
    assert hits
    assert all(h['corp_code']=='00172228' for h in hits)
    assert all(h['report_url'].startswith('https://dart.fss.or.kr/') for h in hits)
    assert get_section(path,hits[0]['id'])['id']==hits[0]['id']


def test_no_unknown_company_sections(env):
    _,path=env
    assert search_sections(path,'99999999',['매출액'])==[]


def test_numerical_parse():
    x=parse_money_condition('2025년 매출액 1,000억 이상 기업')
    assert x=={'metric':'매출액','year':2025,'threshold':100_000_000_000,'op':'>='}
    y=parse_money_condition('2024년 영업이익 20억원 미만')
    assert y['year']==2024 and y['op']=='<' and y['threshold']==2_000_000_000


def test_explorer_financial_is_exact(env):
    repo,path=env
    hits,error=explore(repo,path,'2025년 매출액 1,000억 이상 기업')
    assert not error
    for item in hits:
        value=repo.metric(item['corp_code'],'매출액',2025)
        assert value is not None and value['value'] >= 100_000_000_000


def test_explorer_no_fabricated_hits(env):
    repo,path=env
    hits,error=explore(repo,path,'2025년 매출액 9999999999조 이상 기업')
    assert hits==[] and error is None


def test_no_unsupported_nlp_claims(env):
    repo,path=env
    matches,message=explore(repo,path,'금요일에 주가가 오를 기업')
    assert matches==[]
    assert message is not None


def test_json_selector_rejects_unparseable():
    assert parse_llm_json('hello','selected_ids')==[]
    assert parse_llm_json('{"selected_ids":["abc",2]}','selected_ids')==['abc']
    assert parse_llm_json('```json\n{"queries":["위험요인"]}\n```','queries')==['위험요인']


def test_hash_embeddings_consistent():
    e=HashEmbeddings()
    first=e.embed_query('엔케이 매출액')
    assert first==e.embed_query('엔케이 매출액')
    assert len(first)==384
    assert first!=e.embed_query('완전히 다른 문장')
