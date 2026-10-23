from dataclasses import replace
from types import SimpleNamespace
import json
import pytest
from src.config import Settings
from src.data.section_index import search_sections
from src.services.collector import Collector
from src.rag.citations import used_evidence


class StubModel:
    def __init__(self, content):
        self.content=content
        self.calls=0

    def invoke(self, messages):
        self.calls+=1
        return SimpleNamespace(content=self.content)


def test_report_evidence_exact_cited_only():
    evidence=[{'number':1,'metadata':{'corp_code':'1'}},
              {'number':2,'metadata':{'corp_code':'1'}},
              {'number':3,'metadata':{'corp_code':'1'}}]
    out=used_evidence('매출액 [근거 2] 및 자본 [근거 2]',evidence)
    assert [e['number'] for e in out]==[2]
    assert used_evidence('근거 없습니다',evidence)==[]
    with pytest.raises(ValueError):
        used_evidence('허위 출처 [근거 99]',evidence)


def test_collector_does_not_repeat_selection(tmp_path):
    s=Settings()
    from src.data.section_index import build_section_index
    path=tmp_path/'source.sqlite3'
    build_section_index(s.raw_dir/'report_sections_100.jsonl',path)
    candidates=search_sections(path,'00172228',['위험요인'],limit=3)
    assert candidates
    model=StubModel(json.dumps({'selected_ids':[candidates[0]['id']]}))
    collector=Collector(replace(s,cache_path=tmp_path/'cache.json'),path,model)
    a, cached_first=collector.collect('00172228','엔케이','위험요인 알려줘',['위험요인'])
    b, cached_second=collector.collect('00172228','엔케이','위험요인 알려줘',['위험요인'])
    assert cached_first is False and cached_second is True
    assert model.calls == 1
    assert a == b
    assert all(x['corp_code']=='00172228' for x in b)


def test_planner_keeps_selected_company(tmp_path):
    s=replace(Settings(),cache_path=tmp_path/'cache.json')
    model=StubModel('{"queries":["매출액", "영업이익"]}')
    c=Collector(s,tmp_path/'absent.sqlite3',model)
    assert '엔케이 사업보고서' in c.plan('엔케이','매출액은?')
