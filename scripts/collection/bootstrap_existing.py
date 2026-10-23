"""Restore collection checkpoints from the bundled, independently validated 100-firm snapshot.

This is an offline import of EXISTING OpenDART responses, not a new API collection.
Usage: python -m scripts.collection.bootstrap_existing
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from src.data.repository import DataRepository, validate_dataset
from . import bulk_collect as collect
from .dart_utils import read_csv, write_csv

RAW = collect.PROJECT_ROOT / 'data' / 'raw'


def bootstrap(overwrite: bool = False) -> dict:
    repo = DataRepository(RAW)
    result = validate_dataset(repo, RAW / 'report_sections_100.jsonl')
    if not result['passed'] or result['company_count'] != 100:
        raise RuntimeError('기본 100개 기업 데이터 검증 실패: 체크포인트 복원 중단')
    annual = read_csv(RAW / 'annual_reports_2025_100.csv')
    companies = read_csv(RAW / 'companies_enriched_100.csv')
    finances = read_csv(RAW / 'finance_2025_100.csv')
    if len(annual) != 100 or len(companies) != 100:
        raise RuntimeError('기본 데이터 기업 건수가 100이 아닙니다.')
    ids = {row['corp_code'] for row in annual}
    if ids != {row['corp_code'] for row in companies}:
        raise RuntimeError('기업코드가 파일별로 일치하지 않습니다.')
    collect.make_dirs()
    for row in companies:
        dest = collect.COMPANIES / f"{row['corp_code']}.json"
        if overwrite or not dest.exists():
            collect.json_write(dest, row)
    fin_by_id = defaultdict(list)
    for row in finances:
        fin_by_id[row['corp_code']].append(row)
    for cc, group in fin_by_id.items():
        dest = collect.FINANCE / f'{cc}.json'
        if overwrite or not dest.exists():
            collect.json_write(dest, group)
    # Grouping is bounded by the 100 firms in the supplied snapshot.
    sections = defaultdict(list)
    with (RAW / 'report_sections_100.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            if line.strip():
                obj = json.loads(line)
                sections[obj['corp_code']].append(obj)
    for cc, group in sections.items():
        dest = collect.REPORTS / f'{cc}.json'
        if overwrite or not dest.exists():
            collect.json_write(dest, group)
    write_csv(collect.index_path(100), annual)
    status = collect.summarize(annual)
    if (status['complete_companies'], status['report_sections'], status['finance_rows']) != (100, result['section_count'], result['finance_rows']):
        raise RuntimeError('체크포인트 집계가 기존 데이터 건수와 다릅니다. 기존 체크포인트가 있다면 --overwrite로 재복원하세요.')
    print('기존 100개 기업 자료에서 체크포인트 복원 완료 (OpenDART API 호출 없음)')
    return status


def main():
    parser = argparse.ArgumentParser(description='기존 100개 기업의 오프라인 수집 체크포인트 복원')
    parser.add_argument('--overwrite', action='store_true', help='기존에 생성된 수집 체크포인트를 원본 100개 데이터로 덮어쓰기')
    args = parser.parse_args()
    bootstrap(args.overwrite)


if __name__ == '__main__':
    main()
