"""Source-of-truth OpenDART dataset: 100 companies and structured financials."""
from __future__ import annotations
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import pandas as pd
import re

METRICS = {
    '매출액': ('매출액',),
    '영업이익': ('영업이익', '영업이익(손실)'),
    '당기순이익': ('당기순이익(손실)', '당기순이익'),
    '자산총계': ('자산총계',),
    '부채총계': ('부채총계',),
    '자본총계': ('자본총계',),
}


def parse_amount(value):
    """Missing values remain None, not fake zeros; financial amounts are KRW."""
    if value is None or pd.isna(value):
        return None
    v = str(value).strip().replace(',', '').replace(' ', '')
    if not v or v in {'-', 'N/A', 'nan', 'None'}:
        return None
    if v.startswith('(') and v.endswith(')'):
        v = '-' + v[1:-1]
    try:
        return int(v)
    except ValueError:
        return None


def won_display(value):
    if value is None:
        return '공시 값 없음'
    return f'{value / 100_000_000:,.2f}억 원'


class DataRepository:
    def __init__(self, raw_dir: Path):
        self.raw_dir = Path(raw_dir)
        self.companies = pd.read_csv(self.raw_dir / 'companies_enriched_100.csv', dtype=str).fillna('')
        self.finance = pd.read_csv(self.raw_dir / 'finance_2025_100.csv', dtype=str)
        self.reports = pd.read_csv(self.raw_dir / 'annual_reports_2025_100.csv', dtype=str).fillna('')
        self.company_by_id = {r['corp_code']: r for r in self.companies.to_dict('records')}
        self.finance_by_id = {code: sub for code, sub in self.finance.groupby('corp_code', sort=False)}

    def company(self, corp_code: str) -> dict:
        if corp_code not in self.company_by_id:
            raise KeyError(f'데이터에 없는 기업 코드: {corp_code}')
        return self.company_by_id[corp_code]

    def names(self):
        return [(r['corp_code'], f"{r['corp_name']} ({r['stock_code']})") for r in self.company_by_id.values()]

    def meta_text(self, corp_code: str) -> str:
        c = self.company(corp_code)
        return '\n'.join([
            f"기업명: {c['corp_name']}", f"영문명: {c['corp_eng_name']}",
            f"종목코드: {c['stock_code']}", f"기업고유번호: {c['corp_code']}",
            f"업종 분류 코드(업종명 아님): {c['induty_code']}",
            f"대표자: {c['ceo_nm']}", f"기업구분: {c['corp_cls']}",
            f"사업연도: 2025", f"사업보고서명: {c['report_name']}",
            f"사업보고서 접수일: {c['report_date']}",
            f"원문: {c['report_url']}",
        ])

    def metric(self, corp_code: str, metric: str, year: int = 2025):
        if metric not in METRICS or year not in (2023, 2024, 2025):
            return None
        d = self.finance_by_id.get(corp_code)
        if d is None:
            return None
        choices = d[d['account_nm'].isin(METRICS[metric])].copy()
        if choices.empty:
            return None
        # Prefer consolidated financials; fall back to standalone. IS for P&L / BS for balances.
        statement = 'IS' if metric in ('매출액', '영업이익', '당기순이익') else 'BS'
        preferred = choices[choices['sj_div'] == statement]
        if not preferred.empty:
            choices = preferred
        choices['fs_rank'] = choices['fs_div'].map({'CFS': 0, 'OFS': 1}).fillna(2)
        choices = choices.sort_values('fs_rank')
        field = {2025: 'thstrm_amount', 2024: 'frmtrm_amount', 2023: 'bfefrmtrm_amount'}[year]
        for _, r in choices.iterrows():
            amount = parse_amount(r[field])
            if amount is not None:
                return {'value': amount, 'currency': r['currency'], 'fs_div': r['fs_div'],
                        'year': year, 'metric': metric, 'account_nm': r['account_nm'],
                        'report_url': r['report_url'], 'rcept_no': r['rcept_no']}
        return None

    def overview(self, corp_code: str):
        return {m: self.metric(corp_code, m, 2025) for m in METRICS}


def validate_dataset(repo: DataRepository, section_file: Path):
    import json
    company_ids = set(repo.company_by_id)
    seen_ids, section_ids, count, failed = set(), set(), 0, []
    for r in repo.companies.to_dict('records'):
        cid = r['corp_code']
        if not cid or cid in seen_ids:
            failed.append(f'중복/누락 기업코드: {cid}')
        seen_ids.add(cid)
        if cid not in repo.finance_by_id:
            failed.append(f'재무정보 없음: {cid}')
        if not re.fullmatch(r'\d{6}', r['stock_code']):
            failed.append(f'6자리 종목코드 아님: {cid}')
    with open(section_file, encoding='utf-8') as f:
        for line in f:
            section = json.loads(line)
            count += 1
            section_ids.add(section['corp_code'])
            if section['corp_code'] not in company_ids:
                failed.append(f'알 수 없는 기업 보고서: {section["corp_code"]}')
            c = repo.company_by_id.get(section['corp_code'], {})
            if section['rcept_no'] != c.get('rcept_no'):
                failed.append(f'접수번호 불일치: {section["corp_code"]}')
            if section.get('business_year') != '2025':
                failed.append(f'사업연도 불일치: {section["corp_code"]}')
    missing = company_ids - section_ids
    failed += [f'사업보고서 섹션 없음: {x}' for x in sorted(missing)]
    return {'company_count': len(repo.companies), 'unique_company_count': len(company_ids),
            'finance_rows': len(repo.finance), 'section_count': count,
            'section_company_count': len(section_ids), 'errors': failed[:50],
            'error_count': len(failed), 'passed': not failed}
