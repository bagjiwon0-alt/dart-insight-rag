"""Export a fully collected 100-firm snapshot into the exact RAG input schema.

The default output is a safe preview under data/exports/. Replacing the active
raw dataset requires --replace, validates all relationships first, then resets
local derivative indexes which must be rebuilt.
"""
from __future__ import annotations
import argparse
import json
import shutil
import tempfile
from pathlib import Path

from src.data.repository import DataRepository, validate_dataset
from . import bulk_collect as collect
from .dart_utils import read_csv, write_csv

PROJECT_ROOT = collect.PROJECT_ROOT
RAW = PROJECT_ROOT / 'data' / 'raw'


def _source_copy(src: Path, dest: Path):
    if not src.exists():
        raise FileNotFoundError(f'수집 결과 누락: {src.name}. 먼저 bulk_collect를 실행하세요.')
    shutil.copy2(src, dest)


def export(output_dir: Path | None = None, replace: bool = False):
    source = collect.OUT
    if output_dir and replace:
        raise ValueError('--output-dir와 --replace는 동시에 사용할 수 없습니다.')
    target = RAW if replace else (output_dir or PROJECT_ROOT / 'data' / 'exports' / 'snapshot_100')
    expected = {
        'annual_reports_2025_100.csv': collect.index_path(100),
        'companies_enriched_100.csv': source / 'companies_enriched_all.csv',
        'finance_2025_100.csv': source / 'finance_2025_all.csv',
        'collection_status_100.csv': source / 'collection_status.csv',
        'report_sections_100.jsonl': source / 'report_sections_all.jsonl',
    }
    with tempfile.TemporaryDirectory(prefix='dart_export_') as work:
        temp = Path(work)
        for name, src in expected.items():
            _source_copy(src, temp / name)
        annual = read_csv(temp / 'annual_reports_2025_100.csv')
        companies = read_csv(temp / 'companies_enriched_100.csv')
        statuses = read_csv(temp / 'collection_status_100.csv')
        cids = [row['corp_code'] for row in annual]
        if len(cids) != 100 or len(set(cids)) != 100:
            raise RuntimeError('수집 목록이 고유 기업 100개가 아닙니다.')
        if len(companies) != 100 or {r['corp_code'] for r in companies} != set(cids):
            raise RuntimeError('100개 기업의 기업개황이 모두 수집되지 않았습니다.')
        if len(statuses) != 100 or {r['corp_code'] for r in statuses} != set(cids):
            raise RuntimeError('100개 기업의 수집 상태가 모두 없습니다.')
        if any(row.get('complete') != '1' for row in statuses):
            raise RuntimeError('미완료 수집 기업이 있습니다. 데이터 복제를 중단합니다.')
        test = validate_dataset(DataRepository(temp), temp / 'report_sections_100.jsonl')
        if not test['passed']:
            raise RuntimeError('RAG 입력 데이터 정합성 검사 실패: ' + str(test['errors'][:3]))
        summary = {
            'scope': '100 fully collected companies exported from collection outputs',
            'business_year': 2025,
            'company_count': test['company_count'],
            'report_count': len(annual),
            'company_detail_count': test['company_count'],
            'finance_company_count': len({r['corp_code'] for r in read_csv(temp / 'finance_2025_100.csv')}),
            'finance_rows': test['finance_rows'],
            'report_section_company_count': test['section_company_count'],
            'report_sections': test['section_count'],
            'complete_companies': 100,
            'failed_stages_in_selection': 0,
            'source_archive': 'scripts.collection.bulk_collect outputs',
            'note': 'Snapshot validated for metadata/document matching; embedding chunks are created separately.',
        }
        (temp / 'summary_100.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
        readme = 'OpenDART 2025년 사업보고서 100개 기업의 기업개황·재무·원문 섹션 수집 결과. 수집 및 검증 코드는 scripts/collection/에 있음. 원문 출처: https://opendart.fss.or.kr/ . 외부 재배포 시 이용약관 확인.\n'
        (temp / 'README.txt').write_text(readme, encoding='utf-8')
        target = Path(target)
        if target.exists() and not replace and any(target.iterdir()):
            raise FileExistsError(f'출력 폴더에 이미 파일이 있습니다: {target}. 다른 --output-dir를 사용하세요.')
        target.mkdir(parents=True, exist_ok=True)
        for item in temp.iterdir():
            shutil.copy2(item, target / item.name)
    if replace:
        # This operation is destructive only when explicitly requested.
        shutil.rmtree(PROJECT_ROOT / 'data' / 'chroma', ignore_errors=True)
        shutil.rmtree(PROJECT_ROOT / 'data' / 'cache', ignore_errors=True)
        sqlite = PROJECT_ROOT / 'data' / 'processed' / 'sections.sqlite3'
        sqlite.unlink(missing_ok=True)
        print('활성 원본 데이터 교체 완료. 기존 Chroma/FTS 파생 인덱스를 제거했으므로 prepare_data와 build_index를 다시 실행하세요.')
    print(json.dumps({'output_dir': str(target), 'validated': True, 'dataset': summary}, ensure_ascii=False, indent=2))
    return summary


def main():
    parser=argparse.ArgumentParser(description='완전 수집된 데이터 100개를 DART Insight RAG 입력 포맷으로 내보내기')
    parser.add_argument('--output-dir', type=Path, default=None, help='안전한 새 출력 폴더(기본 data/exports/snapshot_100)')
    parser.add_argument('--replace', action='store_true', help='검증 후 프로젝트 data/raw 교체 + 파생 인덱스 초기화')
    args=parser.parse_args()
    export(args.output_dir, args.replace)


if __name__=='__main__':
    main()
