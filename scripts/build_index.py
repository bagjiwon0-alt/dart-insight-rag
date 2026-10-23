"""python -m scripts.build_index [--full]
Default: all 100 company embeddings; report chunks indexed on demand per question.
--full: all 3820 sections; may be slow and consume GMS embedding credits if enabled.
"""
import argparse
import json
from src.config import Settings
from src.data.repository import DataRepository
from src.data.section_index import build_section_index
from src.indexing.vector import create_stores, index_metadata, index_sections, index_finance


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--full', action='store_true', help='전체 사업보고서 색인(로컬 시간/GMS 호출량 주의)')
    args = p.parse_args()
    settings = Settings().validate()
    repo = DataRepository(settings.raw_dir)
    build_section_index(settings.raw_dir/'report_sections_100.jsonl', settings.sql_path)
    meta, docs = create_stores(settings)
    count = index_metadata(repo, meta)
    print(f'기업 메타데이터 색인: {count} / 원본 기업: {len(repo.companies)}')
    if args.full:
        with open(settings.raw_dir/'report_sections_100.jsonl',encoding='utf-8') as f:
            for i,line in enumerate(f, 1):
                sec = json.loads(line)
                index_sections([sec], docs, settings)
                if i % 100 == 0: print(f'사업보고서 섹션 색인: {i}/3820')
    print(f'사업보고서/재무 청크: {docs._collection.count()}')


if __name__ == '__main__':
    main()
