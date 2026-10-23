"""Tests for the original OpenDART collection code, without any external API call."""
import io
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.collection import bulk_collect as collector
from scripts.collection.dart_utils import DartAPI, extract_sections, read_csv


def test_dart_client_uses_official_host_and_separate_api_key(monkeypatch):
    seen = {}
    class Response:
        status_code=200
        def raise_for_status(self): return None
        def json(self): return {'status':'000','list':[]}
    def mock_get(url, params, timeout):
        seen.update(url=url, params=params, timeout=timeout)
        return Response()
    monkeypatch.setattr('scripts.collection.dart_utils.time.sleep',lambda _:None)
    api=DartAPI('unit-test-not-real-credential')
    api.session.get=mock_get
    result=api.get_json('list.json',{'page_count':10})
    assert result['status']=='000'
    assert seen['url']=='https://opendart.fss.or.kr/api/list.json'
    assert seen['params']['crtfc_key']=='unit-test-not-real-credential'
    assert seen['params']['page_count']==10
    assert api.session.headers['User-Agent']


def test_collector_stops_immediately_on_access_limit(monkeypatch):
    class Response:
        status_code=429
        def close(self):pass
    api=collector.CautiousDartAPI('unit-test-not-real-credential')
    calls=[]
    def mocked(url,params,timeout):
        calls.append(url)
        return Response()
    api.session.get=mocked
    with pytest.raises(RuntimeError,match='429'):
        api.get('company.json',{'corp_code':'00172228'})
    assert len(calls)==1


def test_collector_does_not_research_cached_company_list(monkeypatch,tmp_path):
    monkeypatch.setattr(collector,'OUT',tmp_path)
    src=Path(__file__).resolve().parents[1]/'data'/'raw'/'annual_reports_2025_100.csv'
    (tmp_path/'annual_reports_2025_100.csv').write_bytes(src.read_bytes())
    class NeverCalls:
        def get_json(self,*args,**kwargs):
            raise AssertionError('cache hit should not request OpenDART')
    items=collector.archive_index(100,NeverCalls())
    assert len(items)==100
    assert len({r['corp_code'] for r in items})==100


def test_original_document_zip_to_rag_section():
    # Minimal representative HTML-compatible OpenDART XML snippet.
    xml='''<DOCUMENT><DOCUMENT-NAME>사업보고서</DOCUMENT-NAME><BODY>
      <SECTION-1><TITLE>II. 사업의 내용</TITLE>
      <SECTION-2><TITLE>회사의 주요 사업</TITLE>
      <P>본 회사는 산업용 설비를 생산하고 국내외 고객사에 공급합니다.</P>
      <P>연구개발 및 제조 관련 서비스를 수행하며 주요 사업 현황을 공시합니다.</P>
      </SECTION-2></SECTION-1></BODY></DOCUMENT>'''
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as z:
        z.writestr('20260323001528.xml',xml)
    row={
        'corp_code':'00172228','corp_name':'엔케이','stock_code':'085310',
        'rcept_no':'20260323001528','report_name':'사업보고서 (2025.12)',
        'report_url':'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260323001528',
        'report_date':'20260323'
    }
    sections=extract_sections(stream.getvalue(),row)
    assert len(sections)==1
    sec=sections[0]
    assert sec['corp_code']==row['corp_code']
    assert sec['rcept_no']==row['rcept_no']
    assert sec['business_year']=='2025'
    assert '회사의 주요 사업' in sec['section_title']
    assert '연구개발' in sec['text']
    assert sec['report_url']==row['report_url']


def test_collection_helpers_require_no_openai_api_key():
    root=Path(__file__).resolve().parents[1]
    code='\n'.join((root/'scripts'/'collection'/n).read_text(encoding='utf-8') for n in ('bulk_collect.py','dart_utils.py'))
    assert 'DART_API_KEY' in code
    assert 'OPENAI_API_KEY' not in code
    assert 'api.openai.com' not in code
