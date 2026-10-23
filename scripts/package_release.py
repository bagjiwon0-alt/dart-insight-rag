"""Reproducible distributable ZIP; excludes keys, local indexes and caches."""
from __future__ import annotations
import json
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from src.data.repository import DataRepository, validate_dataset
from src.config import Settings
from scripts.security_audit import audit

ROOT = Path(__file__).resolve().parents[1]
NAME = 'AI 코어프로젝트 2_DARTInsight_지역_반_성명.zip'
ALLOW_TOP = {'app.py','requirements.txt','.env.example','.gitignore','README.md',
             'src','scripts','tests','docs','evaluation','config','data'}


def include(path: Path):
    rel=path.relative_to(ROOT)
    parts=rel.parts
    if not parts or parts[0] not in ALLOW_TOP:
        return False
    if '__pycache__' in parts or '.pytest_cache' in parts or '.git' in parts:
        return False
    if any(x.startswith('.') and x not in ('.env.example','.gitignore') for x in parts):
        return False
    if any(x in ('chroma','processed','cache','exports','export_preview', 'outputs', 'checkpoints','report_zips','company_cache','finance_cache') for x in parts):
        return False
    if parts[:3] == ('scripts', 'collection', 'data') and rel.as_posix() != 'scripts/collection/data/listed_companies_all.csv':
        return False
    if path.suffix in ('.pyc','.sqlite3','.db','.tmp'):
        return False
    if path.name in ('rag_ab_actual.json','mmr_comparison_actual.json'):
        return False
    return path.is_file()


def main():
    issues = audit()
    if issues:
        raise SystemExit('Security review failed: '+', '.join(issues))
    s=Settings()
    report=validate_dataset(DataRepository(s.raw_dir),s.raw_dir/'report_sections_100.jsonl')
    if not report['passed']:
        raise SystemExit('데이터 검증 실패')
    files=sorted([x for x in ROOT.rglob('*') if include(x)],key=str)
    required={'app.py','requirements.txt','.env.example','README.md',
              'data/raw/report_sections_100.jsonl',
              'data/raw/companies_enriched_100.csv',
              'data/raw/finance_2025_100.csv',
              'scripts/collection/bulk_collect.py','scripts/collection/dart_utils.py',
              'scripts/collection/bootstrap_existing.py','scripts/collection/export_snapshot.py',
              'scripts/collection/data/listed_companies_all.csv',
              'scripts/collection/seed/annual_reports_2025_100.csv',
              'docs/요구사항정의서.md', 'docs/RAG_파이프라인_설계문서.md',
              'docs/테스트_검증보고서.md'}
    actual={x.relative_to(ROOT).as_posix() for x in files}
    if required - actual:
        raise SystemExit('필수 파일 누락: '+str(required-actual))
    output = Path.cwd() / "AI 코어프로젝트 2_DARTInsight_서울_15반_박지원.zip"
    with ZipFile(output,'w',ZIP_DEFLATED,compresslevel=8) as z:
        for path in files:
            z.write(path,'DART_Insight/'+path.relative_to(ROOT).as_posix())
    with ZipFile(output) as z:
        corrupt=z.testzip()
        if corrupt:
            raise RuntimeError('압축 손상: '+corrupt)
        names=z.namelist()
        assert len(names)==len(files)
        assert not any('/.env' in name and not name.endswith('.env.example') for name in names)
    print(json.dumps({'file':str(output),'bytes':output.stat().st_size,
                      'source_file_count':len(files),'dataset':report},ensure_ascii=False,indent=2))


if __name__=='__main__': main()
