"""LangGraph retrieve -> generate; citations are parsed and cross-checked."""
from __future__ import annotations
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from src.prompts.templates import ANSWER_SYSTEM
from src.rag.citations import used_evidence
from src.retrieval.search import retrieve_evidence
from src.indexing.vector import index_finance, index_sections


class RagState(TypedDict, total=False):
    corp_code: str
    question: str
    evidence: list[dict]
    answer: str
    citations: list[dict]
    cached_collection: bool


class RagPipeline:
    def __init__(self, repo, settings, meta_store, doc_store, model, collector):
        self.repo = repo
        self.s = settings
        self.meta_store = meta_store
        self.doc_store = doc_store
        self.model = model
        self.collector = collector
        graph = StateGraph(RagState)
        graph.add_node('retrieve', self.retrieve)
        graph.add_node('generate', self.generate)
        graph.add_edge(START, 'retrieve')
        graph.add_edge('retrieve', 'generate')
        graph.add_edge('generate', END)
        self.graph = graph.compile()

    def retrieve(self, state: RagState):
        corp_code = state['corp_code']
        name = self.repo.company(corp_code)['corp_name']
        q = state['question']
        if not q.strip():
            raise ValueError('질문이 비어 있습니다.')
        queries = self.collector.plan(name, q)
        selected, from_cache = self.collector.collect(corp_code, name, q, queries)
        if selected:
            index_sections(selected, self.doc_store, self.s)
        index_finance(self.repo, corp_code, self.doc_store)
        results = retrieve_evidence(self.repo, corp_code, q, self.meta_store,
                                    self.doc_store, self.s)
        return {'evidence': results, 'cached_collection': from_cache}

    def generate(self, state: RagState):
        evidences = state.get('evidence', [])
        if not evidences:
            return {'answer': '제공된 공시자료에서 확인되지 않습니다.', 'citations': []}
        excerpts = []
        for e in evidences:
            md = e['metadata']
            excerpts.append(f"[근거 {e['number']}] 출처: {md.get('source_type')} / "
                            f"기업: {md.get('corp_name')} / 제목: {md.get('title')} / "
                            f"사업연도: {md.get('business_year')}\n본문:\n{e['text'][:4200]}")
        human = '질문: '+state['question']+'\n\n=== 신뢰할 수 있는 근거 자료 ===\n'+'\n\n'.join(excerpts)
        msg = self.model.invoke([('system', ANSWER_SYSTEM), ('human', human)])
        result = msg.content if isinstance(msg.content, str) else str(msg.content)
        cites = used_evidence(result, evidences)
        if not cites:
            return {'answer': result + '\n\n※ 답변에 인용된 근거가 없습니다. 검증되지 않은 정보로 판단하지 마세요.',
                    'citations': []}
        return {'answer': result, 'citations': cites}

    def ask(self, corp_code: str, question: str):
        return self.graph.invoke({'corp_code': corp_code, 'question': question})
