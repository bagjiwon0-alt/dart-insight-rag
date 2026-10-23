"""Offline GMS migration tests (no external GMS requests or HuggingFace download)."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import sys
import pytest
from src.config import Settings, DEFAULT_GMS_BASE_URL, llm_available
from src.llm.gms import create_gms_chat
from src.indexing.local_embed import LocalSemanticEmbeddings
from src.indexing.vector import create_stores, index_metadata


def test_settings_default_is_local_not_openai():
    s = replace(Settings(), gms_key='', embed_provider='local')
    s.validate()
    assert s.gms_base_url == DEFAULT_GMS_BASE_URL
    assert not llm_available(s)
    assert 'gms.ssafy.io' in s.gms_base_url


def test_gms_embedding_requires_gms_key():
    with pytest.raises(RuntimeError, match='GMS_KEY'):
        replace(Settings(), gms_key='', embed_provider='gms').validate()


def test_cannot_accidentally_set_direct_openai_endpoint():
    with pytest.raises(ValueError, match='SSAFY GMS'):
        replace(Settings(), gms_base_url='https://api.openai.com/v1').validate()


def test_gms_chat_sdk_explicitly_points_to_proxy(monkeypatch):
    passed = {}
    class FakeChat:
        def __init__(self, **kwargs):
            passed.update(kwargs)
    monkeypatch.setitem(sys.modules, 'langchain_openai', SimpleNamespace(ChatOpenAI=FakeChat))
    s = replace(Settings(), gms_key='test-do-not-log-me', chat_model='unit-test-model')
    create_gms_chat(s)
    assert passed['base_url'] == DEFAULT_GMS_BASE_URL
    assert passed['api_key'] == 'test-do-not-log-me'
    assert passed['model'] == 'unit-test-model'


def test_local_embedding_adapter_uses_semantic_encoder(monkeypatch):
    from src.indexing import local_embed
    class Emb:
        def __init__(self, values): self.values=values
        def tolist(self): return self.values
    class FakeModel:
        def encode(self, texts, **kwargs):
            assert kwargs['normalize_embeddings'] is True
            return Emb([[1.0, 0.0] for _ in texts])
    monkeypatch.setattr(local_embed, '_model', lambda name: FakeModel())
    emb = LocalSemanticEmbeddings('my-korean-model')
    assert emb.embed_documents(['기업', '매출액']) == [[1.0, 0.0], [1.0, 0.0]]
    assert emb.embed_query('질문') == [1.0, 0.0]


def test_chroma_uses_separate_persistent_fingerprints(monkeypatch,tmp_path):
    seen=[]
    class FakeChroma:
        def __init__(self, **kwargs):
            seen.append(kwargs)
    monkeypatch.setitem(sys.modules,'langchain_chroma',SimpleNamespace(Chroma=FakeChroma))
    s=replace(Settings(),embed_provider='hash',vector_path=tmp_path/'chroma')
    create_stores(s)
    assert len(seen)==2 and seen[0]['persist_directory']==seen[1]['persist_directory']
    first=seen[0]['persist_directory']
    seen.clear()
    create_stores(replace(s,chunk_size=1300))
    assert seen[0]['persist_directory']!=first


def test_metadata_index_does_not_reembed_existing(monkeypatch):
    class Document:
        def __init__(self, page_content, metadata):
            self.page_content=page_content
            self.metadata=metadata
    monkeypatch.setitem(sys.modules,'langchain_core',SimpleNamespace(__path__=[]))
    monkeypatch.setitem(sys.modules,'langchain_core.documents',SimpleNamespace(Document=Document))
    class FakeRepo:
        company_by_id={'001':'x','002':'y'}
        def company(self,cid):
            return {'corp_name':cid,'report_url':'https://dart.fss.or.kr','rcept_no':'2025'}
        def meta_text(self,cid): return 'company '+cid
    class Store:
        def __init__(self):
            self.existing={'001'};self.added=[];self._collection=SimpleNamespace(count=lambda:len(self.existing))
        def get(self,ids,include): return {'ids':[x for x in ids if x in self.existing]}
        def add_documents(self,documents,ids):
            self.added+=ids;self.existing.update(ids)
    st=Store()
    assert index_metadata(FakeRepo(),st)==2
    assert st.added==['002']
    assert index_metadata(FakeRepo(),st)==2
    assert st.added==['002']


def test_evaluation_uses_gms_adapter():
    src=(Path(__file__).resolve().parents[1]/'scripts'/'evaluate_rag.py').read_text(encoding='utf-8')
    assert 'create_gms_chat' in src
    assert 'OPENAI_API_KEY' not in src


def test_app_no_openai_credentials():
    code=(Path(__file__).resolve().parents[1]/'app.py').read_text(encoding='utf-8')
    assert 's.openai_key' not in code
    assert 'create_gms_chat(s)' in code
