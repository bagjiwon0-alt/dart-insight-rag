"""OpenDART API and report text helpers, adapted from the user's original collector.

Used by ``python -m scripts.collection.bulk_collect``. Run that command for
collection; this module is a utility library, not a standalone CLI.
"""
from __future__ import annotations

import csv
import io
import json
import re
import time
import warnings
import zipfile
from pathlib import Path

import requests
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings('ignore', category=XMLParsedAsHTMLWarning)
ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
API = 'https://opendart.fss.or.kr/api'
REPORT_PERIOD = '2025.12'
ANNUAL_NAME = re.compile(r'사업보고서\s*\(\s*2025\.12\s*\)')
TEXT_MAX_PER_SECTION = 1_500_000

def read_csv(path: Path) -> list[dict]:
    with path.open('r', encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict], columns: list[str] | None = None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if columns is None:
        columns = list(rows[0]) if rows else []
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def is_annual_2025(row: dict) -> bool:
    return bool(ANNUAL_NAME.search(row.get('report_name', '')))


def normalize(s: str) -> str:
    return re.sub(r'\s+', ' ', s).strip()


def extract_sections(zip_bytes: bytes, row: dict) -> list[dict]:
    """공시원문 ZIP 내 주 사업보고서 파일을 HTML 호환 파서로 추출.

    DART 문서는 XML 확장자여도 형식상 완전히 well-formed XML이 아닌 사례가 있으므로
    ElementTree 대신 BeautifulSoup(lxml HTML)를 사용한다.
    """
    if not zipfile.is_zipfile(io.BytesIO(zip_bytes)):
        raise RuntimeError('ZIP 대신 오류 응답을 받았습니다. API 인증/호출 제한을 확인하세요.')
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        names = [n for n in z.namelist() if n.lower().endswith('.xml')]
        primary = f'{row["rcept_no"]}.xml'
        candidates = [primary] if primary in names else names
        raw = None
        for name in candidates:
            blob = z.read(name)
            if re.search(r'<DOCUMENT-NAME[^>]*>\s*사업보고서\s*</DOCUMENT-NAME>', blob[:5000].decode('utf-8', 'replace'), flags=re.I):
                raw = blob
                break
        if raw is None:
            raise RuntimeError(f'ZIP 내부에서 사업보고서 본문을 찾지 못함 ({row["rcept_no"]})')
    soup = BeautifulSoup(raw.decode('utf-8', 'replace'), 'lxml')
    body = soup.find('body')
    if not body:
        raise RuntimeError('문서에 본문 BODY가 없습니다.')
    results = []
    sections = body.find_all('section-2') or body.find_all('section-1')
    for sec_i, sec in enumerate(sections):
        heading = sec.find('title', recursive=False)
        section_title = normalize(heading.get_text(' ', strip=True)) if heading else f'본문 {sec_i+1}'
        ancestor = sec.find_parent('section-1')
        ancestor_title = ancestor.find('title', recursive=False) if ancestor else None
        chapter = normalize(ancestor_title.get_text(' ', strip=True)) if ancestor_title else ''
        items = []
        for node in sec.descendants:
            if node.name not in {'p', 'tr'}:
                continue
            if node.find_parent('section-2') is not sec:
                continue
            if node.name == 'p':
                if node.find_parent('table'):
                    continue
                text = normalize(node.get_text(' ', strip=True))
            else:
                cells = node.find_all(['td', 'th', 'tu', 'te'], recursive=False)
                text = ' | '.join(filter(None, (normalize(c.get_text(' ', strip=True)) for c in cells)))
            if text and (not items or items[-1] != text):
                items.append(text)
        # 일부 단락이 SECTION-1 바로 아래에만 있는 공시를 위한 안내.
        content = '\n'.join(items).strip()[:TEXT_MAX_PER_SECTION]
        if len(content) < 30:
            continue
        results.append({
            'id': f'{row["corp_code"]}:{row["rcept_no"]}:section{sec_i:03d}',
            'corp_code': row['corp_code'],
            'corp_name': row['corp_name'],
            'stock_code': row['stock_code'],
            'rcept_no': row['rcept_no'],
            'report_name': row['report_name'],
            'report_date': row.get('report_date',''),
            'report_url': row['report_url'],
            'source_type': 'OpenDART 공시원문',
            'business_year': '2025',
            'section_title': f'{chapter} / {section_title}' if chapter else section_title,
            'text': content,
        })
    return results


class DartAPI:
    def __init__(self, key: str):
        self.key = key
        self.session = requests.Session()
        self.session.headers.update({'User-Agent': 'SSAFY-RAG-Study/1.0 (educational-data-check)'})

    def get(self, name: str, params: dict) -> requests.Response:
        args = dict(params, crtfc_key=self.key)
        for attempt in range(4):
            try:
                response = self.session.get(f'{API}/{name}', params=args, timeout=35)
                response.raise_for_status()
                time.sleep(0.25)
                return response
            except requests.RequestException as exc:
                if attempt >= 3:
                    # 예외 메시지에는 API 키가 포함된 URL이 있을 수 있으므로 원문을 노출하지 않음
                    raise RuntimeError(f'{name} 호출 실패(네트워크 또는 HTTP 오류)') from None
                time.sleep(2 ** attempt)
        raise RuntimeError('API 요청 실패')

    def get_json(self, name: str, params: dict) -> dict:
        try:
            data = self.get(name, params).json()
        except ValueError:
            raise RuntimeError(f'{name} 응답이 JSON이 아닙니다.') from None
        status = data.get('status')
        if status not in ('000', '013'):
            raise RuntimeError(f'{name}: DART 응답 {status} / {data.get("message", "오류")}')
        return data


def company_info(api: DartAPI, row: dict):
    file = DATA / 'company_cache' / f'{row["corp_code"]}.json'
    if file.exists():
        info = json.loads(file.read_text('utf8'))
    else:
        info = api.get_json('company.json', {'corp_code': row['corp_code']})
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(info, ensure_ascii=False, indent=2), 'utf8')
    return {
        **row,
        'corp_cls': info.get('corp_cls', ''),
        'induty_code': info.get('induty_code', ''),
        'ceo_nm': info.get('ceo_nm', ''),
        'est_dt': info.get('est_dt', ''),
        'acc_mt': info.get('acc_mt', ''),
        'hm_url': info.get('hm_url', ''),
    }


def financial_rows(api: DartAPI, row: dict):
    path = DATA / 'finance_cache' / f'{row["corp_code"]}_2025.json'
    if path.exists():
        data = json.loads(path.read_text('utf8'))
    else:
        data = api.get_json('fnlttSinglAcnt.json', {
            'corp_code': row['corp_code'], 'bsns_year': '2025', 'reprt_code': '11011'
        })
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), 'utf8')
    if data.get('status') == '013':
        return []
    return [{
        'corp_code': row['corp_code'], 'corp_name': row['corp_name'],
        'report_url': row['report_url'],
        **record,
    } for record in data.get('list', [])]
