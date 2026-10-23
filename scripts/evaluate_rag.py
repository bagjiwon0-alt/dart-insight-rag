"""F2015: live before/after comparison requiring an accessible SSAFY GMS account.
Never fabricate answers or automatic accuracy grades.
"""
import json
from src.config import Settings
from src.data.repository import DataRepository
from src.data.section_index import build_section_index
from src.indexing.vector import create_stores, index_metadata
from src.rag.graph import RagPipeline
from src.services.collector import Collector


def main():
    from src.llm.gms import create_gms_chat
    s=Settings().validate()
    if not s.gms_key:
        raise SystemExit('GMS_KEY 필요')
    repo=DataRepository(s.raw_dir)
    build_section_index(s.raw_dir/'report_sections_100.jsonl',s.sql_path)
    meta,docs=create_stores(s)
    index_metadata(repo,meta)
    llm=create_gms_chat(s)
    rag=RagPipeline(repo,s,meta,docs,llm,Collector(s,s.sql_path,llm))
    questions=json.loads((s.root/'evaluation'/'questions.json').read_text(encoding='utf-8'))
    actual=[]
    for case in questions:
        # The no-RAG baseline deliberately receives no source documents.
        no_rag=llm.invoke([('system','한국어로 정확히 답변하세요. 근거가 없으면 모른다고 하세요.'),
                           ('human',case['question'])]).content
        with_rag=rag.ask(case['corp_code'],case['question'])
        actual.append({'corp_code':case['corp_code'],'question':case['question'],
                       'without_rag':no_rag,'with_rag':with_rag['answer'],
                       'citation_count':len(with_rag.get('citations',[])),
                       'accuracy_review':'수동 검증 필요'})
        print('완료:',case['question'])
    target=s.root/'evaluation'/'rag_ab_actual.json'
    target.write_text(json.dumps(actual,ensure_ascii=False,indent=2),encoding='utf-8')
    print('실제 모델 호출 결과 저장:',target)


if __name__=='__main__': main()
