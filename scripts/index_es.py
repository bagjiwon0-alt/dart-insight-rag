"""Index the bundled OpenDART dataset into Elasticsearch for full-text search and Kibana.

    python -m scripts.index_es                # ES_URL from .env, default http://localhost:9200
    python -m scripts.index_es --url http://localhost:9200

Creates (and re-creates on every run):
  dart-sections   3,820 report sections, Korean nori analyzer on title/body
  dart-finance    2,635 financial statement rows, amounts as numbers (KRW)
  dart-companies  100 companies with 2025/2024 key metrics for dashboards
and creates dart-rag-logs (RAG query monitoring) only if it does not exist yet.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os

import pandas as pd

from src.config import Settings
from src.data.repository import METRICS, parse_amount
from src.elastic.es import LOG_MAPPING, EsClient, log_index

SECTIONS, FINANCE, COMPANIES = 'dart-sections', 'dart-finance', 'dart-companies'

MARKET = {'Y': '유가증권시장', 'K': '코스닥', 'N': '코넥스', 'E': '기타'}

# KSIC (한국표준산업분류) 2-digit divisions that appear in listed-company data.
KSIC_DIVISION = {
    '10': '식료품', '11': '음료', '13': '섬유제품', '14': '의복·모피', '15': '가죽·가방·신발',
    '16': '목재·나무제품', '17': '펄프·종이', '18': '인쇄·기록매체', '19': '석유정제품',
    '20': '화학제품', '21': '의약품', '22': '고무·플라스틱', '23': '비금속 광물제품',
    '24': '1차 금속', '25': '금속가공제품', '26': '전자부품·컴퓨터·통신장비',
    '27': '의료·정밀·광학기기', '28': '전기장비', '29': '기타 기계·장비', '30': '자동차·트레일러',
    '31': '기타 운송장비', '32': '가구', '33': '기타 제품', '35': '전기·가스', '41': '종합 건설',
    '42': '전문직별 공사', '45': '자동차 판매', '46': '도매', '47': '소매', '49': '육상 운송',
    '50': '수상 운송', '51': '항공 운송', '52': '창고·운송 서비스', '55': '숙박', '56': '음식점',
    '58': '출판(소프트웨어 포함)', '59': '영상·오디오', '60': '방송', '61': '통신',
    '62': '컴퓨터 프로그래밍·SI', '63': '정보 서비스', '64': '금융', '65': '보험·연금',
    '66': '금융·보험 서비스', '68': '부동산', '70': '연구개발', '71': '전문 서비스',
    '72': '건축기술·엔지니어링', '73': '기타 과학기술 서비스', '74': '사업시설 관리',
    '75': '사업지원 서비스', '85': '교육', '86': '보건', '90': '창작·예술·여가', '91': '스포츠·오락',
}


def industry_name(code: str) -> str:
    code = (code or '').strip()
    if len(code) < 2:
        return '미분류'
    return KSIC_DIVISION.get(code[:2], f'기타(KSIC {code[:2]})')


def text_analysis(use_nori: bool) -> dict:
    if not use_nori:
        return {}
    return {'analysis': {
        'tokenizer': {'ko_tok': {'type': 'nori_tokenizer', 'decompound_mode': 'mixed'}},
        'analyzer': {'ko': {'type': 'custom', 'tokenizer': 'ko_tok',
                            'filter': ['nori_part_of_speech', 'nori_readingform', 'lowercase']}},
    }}


def section_mapping(use_nori: bool) -> dict:
    analyzer = 'ko' if use_nori else 'standard'
    return {
        'settings': {'number_of_shards': 1, 'number_of_replicas': 0, **text_analysis(use_nori)},
        'mappings': {'properties': {
            'corp_code': {'type': 'keyword'}, 'corp_name': {'type': 'keyword'},
            'stock_code': {'type': 'keyword'}, 'market': {'type': 'keyword'},
            'industry': {'type': 'keyword'}, 'induty_code': {'type': 'keyword'},
            'rcept_no': {'type': 'keyword'}, 'report_name': {'type': 'keyword'},
            'report_date': {'type': 'date', 'format': 'yyyyMMdd'},
            'report_url': {'type': 'keyword', 'index': False},
            'source_type': {'type': 'keyword'}, 'business_year': {'type': 'keyword'},
            'chapter': {'type': 'keyword'},
            'section_title': {'type': 'text', 'analyzer': analyzer,
                              'fields': {'raw': {'type': 'keyword', 'ignore_above': 256}}},
            'text': {'type': 'text', 'analyzer': analyzer},
            'text_length': {'type': 'integer'},
        }},
    }


FINANCE_MAPPING = {
    'settings': {'number_of_shards': 1, 'number_of_replicas': 0},
    'mappings': {'properties': {
        'corp_code': {'type': 'keyword'}, 'corp_name': {'type': 'keyword'},
        'market': {'type': 'keyword'}, 'industry': {'type': 'keyword'},
        'bsns_year': {'type': 'keyword'}, 'reprt_code': {'type': 'keyword'},
        'fs_div': {'type': 'keyword'}, 'sj_div': {'type': 'keyword'},
        'account_nm': {'type': 'keyword'}, 'currency': {'type': 'keyword'},
        'thstrm_amount': {'type': 'long'}, 'frmtrm_amount': {'type': 'long'},
        'bfefrmtrm_amount': {'type': 'long'},
        'report_url': {'type': 'keyword', 'index': False},
    }},
}

METRIC_FIELDS = {'매출액': 'revenue', '영업이익': 'operating_income', '당기순이익': 'net_income',
                 '자산총계': 'total_assets', '부채총계': 'total_liabilities', '자본총계': 'total_equity'}

COMPANY_MAPPING = {
    'settings': {'number_of_shards': 1, 'number_of_replicas': 0},
    'mappings': {'properties': {
        'corp_code': {'type': 'keyword'}, 'corp_name': {'type': 'keyword'},
        'stock_code': {'type': 'keyword'}, 'market': {'type': 'keyword'},
        'industry': {'type': 'keyword'}, 'induty_code': {'type': 'keyword'},
        'ceo_nm': {'type': 'keyword'}, 'est_year': {'type': 'integer'},
        'report_date': {'type': 'date', 'format': 'yyyyMMdd'},
        'fs_div': {'type': 'keyword'}, 'section_count': {'type': 'integer'},
        **{f'{f}_{y}': {'type': 'long'} for f in METRIC_FIELDS.values() for y in (2025, 2024)},
        'revenue_growth_pct': {'type': 'float'}, 'operating_margin_pct': {'type': 'float'},
        'debt_ratio_pct': {'type': 'float'},
    }},
}


def load_companies(raw_dir) -> dict:
    df = pd.read_csv(raw_dir / 'companies_enriched_100.csv', dtype=str).fillna('')
    return {r['corp_code']: r for r in df.to_dict('records')}


def iter_sections(raw_dir, companies):
    with open(raw_dir / 'report_sections_100.jsonl', encoding='utf-8') as fh:
        for line in fh:
            d = json.loads(line)
            c = companies.get(d['corp_code'], {})
            title = d.get('section_title', '')
            yield {
                '_id': d['id'],
                **{k: d.get(k, '') for k in ('corp_code', 'corp_name', 'stock_code', 'rcept_no',
                                             'report_name', 'report_date', 'report_url',
                                             'source_type', 'business_year', 'text')},
                'section_title': title,
                'chapter': title.split(' / ')[0].strip() or '미분류',
                'market': MARKET.get(c.get('corp_cls', ''), '기타'),
                'industry': industry_name(c.get('induty_code', '')),
                'induty_code': c.get('induty_code', ''),
                'text_length': len(d.get('text', '')),
            }


def iter_finance(raw_dir, companies):
    df = pd.read_csv(raw_dir / 'finance_2025_100.csv', dtype=str).fillna('')
    for i, r in enumerate(df.to_dict('records')):
        c = companies.get(r['corp_code'], {})
        key = f"{i}|{r['corp_code']}|{r['fs_div']}|{r['sj_div']}|{r['account_nm']}"
        yield {
            '_id': hashlib.sha1(key.encode('utf-8')).hexdigest(),
            **{k: r[k] for k in ('corp_code', 'corp_name', 'bsns_year', 'reprt_code', 'fs_div',
                                 'sj_div', 'account_nm', 'currency', 'report_url')},
            'market': MARKET.get(c.get('corp_cls', ''), '기타'),
            'industry': industry_name(c.get('induty_code', '')),
            'thstrm_amount': parse_amount(r['thstrm_amount']),
            'frmtrm_amount': parse_amount(r['frmtrm_amount']),
            'bfefrmtrm_amount': parse_amount(r['bfefrmtrm_amount']),
        }


def _pct(num, den):
    if num is None or not den:
        return None
    return round(num / den * 100, 2)


def iter_company_docs(raw_dir, companies, section_counts):
    fin = pd.read_csv(raw_dir / 'finance_2025_100.csv', dtype=str).fillna('')
    for code, c in companies.items():
        rows = fin[fin['corp_code'] == code]
        # Consolidated statements first, same rule the Streamlit app uses.
        fs_div = 'CFS' if (rows['fs_div'] == 'CFS').any() else 'OFS'
        rows = rows[rows['fs_div'] == fs_div]
        doc = {
            '_id': code, 'corp_code': code, 'corp_name': c['corp_name'],
            'stock_code': c.get('stock_code', ''), 'market': MARKET.get(c.get('corp_cls', ''), '기타'),
            'industry': industry_name(c.get('induty_code', '')), 'induty_code': c.get('induty_code', ''),
            'ceo_nm': c.get('ceo_nm', ''), 'report_date': c.get('report_date') or None,
            'est_year': int(c['est_dt'][:4]) if c.get('est_dt', '')[:4].isdigit() else None,
            'fs_div': fs_div if len(rows) else None,
            'section_count': section_counts.get(code, 0),
        }
        for metric, field in METRIC_FIELDS.items():
            hit = rows[rows['account_nm'].isin(METRICS[metric])]
            first = hit.iloc[0] if len(hit) else None
            doc[f'{field}_2025'] = parse_amount(first['thstrm_amount']) if first is not None else None
            doc[f'{field}_2024'] = parse_amount(first['frmtrm_amount']) if first is not None else None
        r25, r24 = doc['revenue_2025'], doc['revenue_2024']
        doc['revenue_growth_pct'] = _pct(None if r25 is None or r24 is None else r25 - r24,
                                         abs(r24) if r24 else None)
        doc['operating_margin_pct'] = _pct(doc['operating_income_2025'], r25)
        doc['debt_ratio_pct'] = _pct(doc['total_liabilities_2025'], doc['total_equity_2025'])
        yield doc


def with_ids(docs):
    """Move the private _id key out of the document body into the bulk action."""
    for d in docs:
        d['doc_id'] = d.pop('_id')
        yield d


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--url', default=os.getenv('ES_URL', '').strip() or 'http://localhost:9200')
    args = ap.parse_args()

    s = Settings()
    es = EsClient(args.url)
    info = es.get('/')
    print(f"Elasticsearch {info['version']['number']} @ {args.url}")
    use_nori = es.has_plugin('analysis-nori')
    if not use_nori:
        print('경고: analysis-nori 플러그인이 없어 standard 분석기로 색인합니다. '
              '(bin/elasticsearch-plugin install analysis-nori)')

    companies = load_companies(s.raw_dir)
    section_counts: dict[str, int] = {}

    for index, mapping in ((SECTIONS, section_mapping(use_nori)), (FINANCE, FINANCE_MAPPING),
                           (COMPANIES, COMPANY_MAPPING)):
        es.delete_index(index)
        es.create_index(index, mapping)

    def counted_sections():
        for d in iter_sections(s.raw_dir, companies):
            section_counts[d['corp_code']] = section_counts.get(d['corp_code'], 0) + 1
            yield d

    n_sec = es.bulk(SECTIONS, with_ids(counted_sections()), id_field='doc_id', batch=100)
    n_fin = es.bulk(FINANCE, with_ids(iter_finance(s.raw_dir, companies)), id_field='doc_id')
    n_co = es.bulk(COMPANIES, with_ids(iter_company_docs(s.raw_dir, companies, section_counts)),
                   id_field='doc_id')

    if not es.exists(log_index()):
        es.create_index(log_index(), LOG_MAPPING)
        print(f'{log_index()} 인덱스를 새로 만들었습니다 (RAG 질의 모니터링).')

    for index, sent in ((SECTIONS, n_sec), (FINANCE, n_fin), (COMPANIES, n_co)):
        print(f'{index:15s} 전송 {sent:,}건 / 색인 {es.count(index):,}건')
    print('분석기:', 'nori (한국어 형태소)' if use_nori else 'standard')


if __name__ == '__main__':
    main()
