"""F2014 comparison. Run only after creating report chunks via actual questions.
Usage: python -m scripts.compare_retrievers --corp-code 00172228 --query '주요 사업 위험요인'
"""
import argparse
import json
from dataclasses import replace
from src.config import Settings
from src.data.repository import DataRepository
from src.indexing.vector import create_stores
from src.retrieval.search import retrieve_evidence


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--corp-code',default='00172228')
    parser.add_argument('--query',default='2025년 회사의 주요 사업 위험요인은?')
    args=parser.parse_args()
    settings=Settings().validate()
    repo=DataRepository(settings.raw_dir)
    meta, docs=create_stores(settings)
    if meta._collection.count()==0 or docs._collection.count()==0:
        raise SystemExit('먼저 기업 색인을 생성하고 질문을 실행해 사업보고서 청크를 색인해야 합니다.')
    out={}
    for mode in ['similarity','mmr']:
        found=retrieve_evidence(repo,args.corp_code,args.query,meta,docs,replace(settings,search_mode=mode))
        out[mode]=[{'id':x['metadata'].get('chunk_id',x['metadata'].get('document_id')),
                    'title':x['metadata'].get('title')} for x in found]
    settings.root.joinpath('evaluation','mmr_comparison_actual.json').write_text(
        json.dumps({'corp_code':args.corp_code,'question':args.query,
                    'results':out},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(out,ensure_ascii=False,indent=2))


if __name__=='__main__': main()
