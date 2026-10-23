"""OpenDART 2025.12 사업보고서 대량 수집: 목록 -> 원문 -> 개황 -> 재무.

기존 10개 기업 데이터가 seed/에 포함되어 있으며 실제로 수집이 완료된 단계는 재호출하지 않는다.

    python -m scripts.collection.bootstrap_existing  # restore 100 known firms offline
    python -m scripts.collection.bulk_collect --target 100 --status
    python -m scripts.collection.bulk_collect --target 150 --max-new 10
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import time
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
import requests
from .dart_utils import (DartAPI, API, ANNUAL_NAME, extract_sections,
                        company_info, financial_rows, read_csv, write_csv)

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parents[1]
DATA = ROOT / 'data'
SEED = ROOT / 'seed'
OUT = ROOT / 'outputs'
CHECKPOINTS = ROOT / 'checkpoints'
REPORTS = CHECKPOINTS / 'reports'
COMPANIES = CHECKPOINTS / 'companies'
FINANCE = CHECKPOINTS / 'finance'
FAILURES = CHECKPOINTS / 'failures'
FROM_DATE = '20260301'
TO_DATE = '20260430'
DOC_LIMIT = 50 * 1024 * 1024  # 원문 ZIP 한 건 다운로드 상한 50MB


class CautiousDartAPI(DartAPI):
    """요청량 제한/서버 오류 시 재시도 폭주를 방지한다."""

    def get(self, name: str, params: dict):
        args = {**params, 'crtfc_key': self.key}
        for attempt in range(3):
            try:
                response = self.session.get(f'{API}/{name}', params=args, timeout=45)
                status = response.status_code
                if status in (429, 403):
                    response.close()
                    raise RuntimeError(f'DART HTTP {status} 호출 제한/접근 오류: 요청을 중단하세요')
                if status in (500, 502, 503, 504):
                    response.close()
                    if attempt < 2:
                        time.sleep(2 ** attempt)
                        continue
                    raise RuntimeError(f'DART HTTP {status} 서버 오류')
                if status >= 400:
                    response.close()
                    raise RuntimeError(f'DART HTTP {status} 요청 오류')
                time.sleep(0.5)
                return response
            except requests.RequestException:
                if attempt == 2:
                    raise RuntimeError('DART 네트워크 오류; 기존 결과는 보존됨') from None
                time.sleep(2 ** attempt)
        raise RuntimeError('DART 요청 실패')
FINANCE_COLUMNS = [
    'corp_code','corp_name','report_url','rcept_no','bsns_year','reprt_code',
    'fs_div','sj_div','account_nm','thstrm_nm','thstrm_amount','frmtrm_nm',
    'frmtrm_amount','bfefrmtrm_nm','bfefrmtrm_amount','currency'
]


def make_dirs():
    for p in (DATA, OUT, CHECKPOINTS, REPORTS, COMPANIES, FINANCE, FAILURES):
        p.mkdir(parents=True, exist_ok=True)


def json_write(path: Path, data):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    tmp.replace(path)


def json_read(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def index_path(target: int) -> Path:
    return OUT / f'annual_reports_2025_{target}.csv'


def archive_index(target: int, api: DartAPI):
    """2025.12 사업보고서만 조회, KOSPI+KOSDAQ, 고유번호 기준 중복 제거.

    과거 검증 완료된 100개는 우선 유지하여 seed 10개와의 연결을 보존한다.
    """
    cached = index_path(target)
    if cached.exists():
        rows = read_csv(cached)
        if len(rows) >= target and all(ANNUAL_NAME.search(r.get('report_name', '')) for r in rows[:target]):
            print(f'목록 캐시 재사용: {len(rows)}개')
            return rows[:target]

    known = {r['corp_code']: r for r in read_csv(DATA / 'listed_companies_all.csv')}
    bundled = PROJECT_ROOT / 'data' / 'raw' / 'annual_reports_2025_100.csv'
    original = read_csv(bundled if bundled.exists() else SEED / 'annual_reports_2025_100.csv')
    chosen = {r['corp_code']: r for r in original if ANNUAL_NAME.search(r.get('report_name', ''))}
    if not chosen:
        raise RuntimeError('시드 사업보고서 목록이 비었습니다.')
    print(f'기존 목록 {len(chosen)}건 확인; 목표 {target}건까지 추가 검색')

    for page in range(1, 1001):
        if len(chosen) >= target:
            break
        result = api.get_json('list.json', {
            'bgn_de': FROM_DATE, 'end_de': TO_DATE,
            'last_reprt_at': 'Y',
            'pblntf_ty': 'A', 'pblntf_detail_ty': 'A001',
            'page_no': page, 'page_count': 100,
            'sort': 'date', 'sort_mth': 'desc',
        })
        if result.get('status') == '013':
            break
        for item in result.get('list', []):
            cc = item.get('corp_code', '')
            nm = item.get('report_nm', '')
            if (cc in chosen or cc not in known or
                item.get('corp_cls') not in ('Y', 'K') or
                not ANNUAL_NAME.search(nm)):
                continue
            rno = item.get('rcept_no', '')
            if not rno:
                continue
            chosen[cc] = {
                **known[cc],
                'report_name': nm,
                'report_date': item.get('rcept_dt', ''),
                'rcept_no': rno,
                'report_url': f'https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rno}',
                'source': 'OpenDART',
                'collected_date': date.today().isoformat(),
            }
        print(f'  공시검색 {page}페이지: 서로 다른 2025.12 사업보고서 {len(chosen):,}개')
        # 매 페이지마다 체크포인트 저장 (중단돼도 지금까지 찾은 것은 보존).
        write_csv(OUT / 'annual_reports_2025_partial.csv', list(chosen.values()))
        if page >= int(result.get('total_page', page)):
            break

    rows = list(chosen.values())[:target]
    write_csv(cached, rows)
    print(f'목록 저장: {cached} ({len(rows):,}개)')
    if len(rows) < target:
        print('주의: 정한 기간과 상장구분에서 목표 건수 미달; 무리하게 임의 보고서를 섞지 않음')
    return rows


def seed_existing():
    """기존 성공 데이터 10곳을 단계별 체크포인트로 이전(재호출 방지)."""
    company_file = SEED / 'companies_enriched_10firms.csv'
    if company_file.exists():
        for r in read_csv(company_file):
            p = COMPANIES / f'{r["corp_code"]}.json'
            if not p.exists():
                json_write(p, r)
    financial_file = SEED / 'finance_2025_10firms.csv'
    if financial_file.exists():
        by_corp = defaultdict(list)
        for r in read_csv(financial_file):
            by_corp[r['corp_code']].append(r)
        for corp, rr in by_corp.items():
            p = FINANCE / f'{corp}.json'
            if not p.exists():
                json_write(p, rr)
    report_file = SEED / 'rag_sections_10firms.jsonl'
    if report_file.exists():
        by_corp = defaultdict(list)
        with report_file.open(encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    x = json.loads(line)
                    by_corp[x['corp_code']].append(x)
        for corp, rr in by_corp.items():
            p = REPORTS / f'{corp}.json'
            if not p.exists():
                json_write(p, rr)
    print('기존 10개 기업 수집 결과 시드 복원 완료 (이미 수집된 단계는 재요청하지 않음)')


def zip_download(api: DartAPI, row: dict):
    """서버 오류 XML/JSON을 ZIP으로 착각하지 않고 크기를 제한."""
    filename = DATA / 'report_zips' / f'{row["rcept_no"]}.zip'
    if filename.exists() and zipfile.is_zipfile(filename):
        return filename.read_bytes()
    filename.parent.mkdir(parents=True, exist_ok=True)
    response = api.get('document.xml', {'rcept_no': row['rcept_no']})
    data = response.content
    if len(data) > DOC_LIMIT:
        raise RuntimeError('공시 원문 ZIP이 50MB를 초과하여 건너뜀')
    if not zipfile.is_zipfile(io.BytesIO(data)):
        message = data[:300].decode('utf-8', 'replace').replace('\n', ' ')
        if '020' in message or '한도' in message:
            raise RuntimeError('DART 호출 제한(020)으로 중단 필요')
        raise RuntimeError('공시 원문이 ZIP이 아님; 응답/접수번호 확인 필요')
    filename.write_bytes(data)
    return data


def collect_one(api: DartAPI, row: dict):
    cc = row['corp_code']
    errors = []
    report_p = REPORTS / f'{cc}.json'
    company_p = COMPANIES / f'{cc}.json'
    finance_p = FINANCE / f'{cc}.json'
    if not report_p.exists():
        try:
            content = zip_download(api, row)
            sections = extract_sections(content, row)
            if not sections:
                raise RuntimeError('보고서 본문 추출 섹션이 0개')
            json_write(report_p, sections)
        except Exception as exc:
            errors.append({'corp_code': cc, 'corp_name': row['corp_name'],
                           'stage': 'report', 'reason': str(exc)})
    if not company_p.exists():
        try:
            data = company_info(api, row)
            json_write(company_p, data)
        except Exception as exc:
            errors.append({'corp_code': cc, 'corp_name': row['corp_name'],
                           'stage': 'company', 'reason': str(exc)})
    if not finance_p.exists():
        try:
            data = financial_rows(api, row)
            json_write(finance_p, data)  # 공시 주요계정이 없는 경우 빈 목록도 저장
        except Exception as exc:
            errors.append({'corp_code': cc, 'corp_name': row['corp_name'],
                           'stage': 'finance', 'reason': str(exc)})
    failure_file = FAILURES / f'{cc}.json'
    if errors:
        json_write(failure_file, errors)
    else:
        failure_file.unlink(missing_ok=True)
    return errors


def summarize(rows: list[dict]):
    company_rows, finance_rows, failures, statuses = [], [], [], []
    n_docs = n_comp = n_fin = n_complete = 0
    section_count = 0
    report_path = OUT / 'report_sections_all.jsonl'
    with report_path.open('w', encoding='utf-8') as f:
        for row in rows:
            cc = row['corp_code']
            rp, cp, fp = REPORTS / f'{cc}.json', COMPANIES / f'{cc}.json', FINANCE / f'{cc}.json'
            ok_r, ok_c, ok_f = rp.exists(), cp.exists(), fp.exists()
            n_docs += int(ok_r)
            n_comp += int(ok_c)
            n_fin += int(ok_f)
            n_complete += int(ok_r and ok_c and ok_f)
            statuses.append({**row,
                'report_ok': int(ok_r), 'company_ok': int(ok_c), 'finance_ok': int(ok_f),
                'complete': int(ok_r and ok_c and ok_f)})
            if ok_r:
                for sec in json_read(rp):
                    f.write(json.dumps(sec, ensure_ascii=False) + '\n')
                    section_count += 1
            if ok_c: company_rows.append(json_read(cp))
            if ok_f: finance_rows.extend(json_read(fp))
            failure_file = FAILURES / f'{cc}.json'
            if failure_file.exists(): failures.extend(json_read(failure_file))
    write_csv(OUT / 'companies_enriched_all.csv', company_rows)
    write_csv(OUT / 'finance_2025_all.csv', finance_rows, FINANCE_COLUMNS)
    write_csv(OUT / 'collection_status.csv', statuses)
    write_csv(OUT / 'failures.csv', failures, ['corp_code','corp_name','stage','reason'])
    stats = {'target_listed':len(rows), 'report_companies':n_docs,
             'company_detail_companies':n_comp, 'finance_response_companies':n_fin,
             'complete_companies':n_complete, 'report_sections':section_count,
             'finance_rows':len(finance_rows), 'failed_stages':len(failures)}
    json_write(OUT / 'summary.json', stats)
    print('\n===== 수집 현황 =====')
    for k,v in stats.items(): print(f'  {k}: {v:,}')
    print('결과물:', OUT)
    return stats


def main():
    parser = argparse.ArgumentParser(description='OpenDART 2025.12 결산 사업보고서 대량 수집')
    parser.add_argument('--target', type=int, default=100, help='목록 목표 기업 수 (기본값 100; 확장 가능)')
    parser.add_argument('--max-new', type=int, default=100,
                        help='이번 실행에서 신규 처리할 기업의 최대 수 (기본값 100)')
    parser.add_argument('--list-only', action='store_true', help='공시 연결 기업 목록만 확보')
    parser.add_argument('--status', action='store_true', help='현재 목록을 기준으로 로컬 수집현황 확인')
    args = parser.parse_args()
    if not 1 <= args.target <= 3500: parser.error('--target은 1~3500')
    if not 1 <= args.max_new <= 3500: parser.error('--max-new는 1~3500')
    make_dirs()
    seed_existing()
    if args.status:
        p = index_path(args.target)
        if not p.exists():
            print('아직 해당 목표의 목록 파일이 없습니다. 먼저 --list-only 실행.')
            return
        summarize(read_csv(p))
        return
    load_dotenv(PROJECT_ROOT / '.env')
    key = os.getenv('DART_API_KEY', '').strip()
    if not key:
        raise RuntimeError('프로젝트 루트 .env에 DART_API_KEY를 설정하세요. 키를 출력하거나 공유하지 마세요.')
    api = CautiousDartAPI(key)
    rows = archive_index(args.target, api)
    if args.list_only:
        print('목록 수집만 완료. 다음: python -m scripts.collection.bulk_collect --target 100 --max-new 100')
        return
    processed = 0
    for i,row in enumerate(rows,1):
        cc = row['corp_code']
        paths = [REPORTS / f'{cc}.json', COMPANIES / f'{cc}.json', FINANCE / f'{cc}.json']
        if all(x.exists() for x in paths):
            continue
        if processed >= args.max_new:
            break
        processed += 1
        print(f'[{i}/{len(rows)}] 신규 처리 {processed}/{args.max_new}: {row["corp_name"]} ({cc})')
        errors = collect_one(api, row)
        if errors:
            print('  일부 실패:', ' / '.join(x['stage'] + ':' + x['reason'][:100] for x in errors))
            if any(('020' in x['reason'] or '한도' in x['reason'] or '요청 제한' in x['reason'] or 'HTTP 429' in x['reason'] or 'HTTP 403' in x['reason'] or '접근 오류' in x['reason']) for x in errors):
                print('DART 호출 한도 감지. 이 실행은 중단하고 나중에 재시작하세요.')
                break
        else:
            print('  원문 / 기업개황 / 주요재무계정 확인됨')
    summarize(rows)
    print('재실행하면 완료된 기업은 건너뛰고 미완료 단계만 다시 시도합니다.')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, KeyboardInterrupt) as exc:
        print('중단:', exc, file=sys.stderr)
        raise SystemExit(1)
