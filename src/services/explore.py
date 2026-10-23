"""Conservative natural-language filtering: numerical claims from actual CSV.
Text criteria require literal occurrence in original report, not inferred sector labels.
"""
import re
from src.data.section_index import find_companies_mentioning

METRIC_WORDS = ('영업이익', '당기순이익', '매출액', '자산총계', '부채총계', '자본총계')


def parse_money_condition(question: str):
    metric = next((m for m in METRIC_WORDS if m in question), None)
    if not metric and '매출' in question:
        metric = '매출액'
    if not metric:
        return None
    year_match = re.search(r'20(23|24|25)\s*년?', question)
    year = int(year_match.group()[:4]) if year_match else 2025
    patt = r'([\d,]+(?:\.\d+)?)\s*(조|억|만|원)(?:\s*원)?'
    match = re.search(patt, question)
    if not match:
        return None
    n = float(match.group(1).replace(',', ''))
    amount = int(n * {'조': 1_000_000_000_000, '억': 100_000_000,
                      '만': 10_000, '원': 1}[match.group(2)])
    if re.search('이하|미만|적은|작은|넘지', question):
        compare = '<' if '미만' in question or '적은' in question or '작은' in question else '<='
    else:
        compare = '>' if re.search('초과|넘는|넘어', question) else '>='
    return {'metric': metric, 'year': year, 'threshold': amount, 'op': compare}


def _passes(a, op, b):
    return {'>=': lambda: a >= b, '>': lambda: a > b,
            '<=': lambda: a <= b, '<': lambda: a < b}[op]()


def parse_keyword(question: str):
    # Text search is explicitly reported as 'mentioned in the report', not an industry conclusion.
    match = re.search(r'([^\s]{2,25}?)\s*(?:관련|사업|산업|업종|분야)', question)
    if match:
        return match.group(1).strip('"\'.,')
    match = re.search(r'(.{2,30}?)\s*(?:언급|공시|연구개발)', question)
    return match.group(1).strip() if match else None


def explore(repo, db_path, question: str):
    cond = parse_money_condition(question)
    keyword = parse_keyword(question)
    if not cond and not keyword:
        names = [(cid, r['corp_name']) for cid, r in repo.company_by_id.items()
                 if r['corp_name'] in question]
        if names:
            return [{'corp_code': cid, 'corp_name': name, 'reason': '요청한 기업명 정확히 일치'}
                    for cid, name in names], None
        return [], '현재는 재무 수치 조건(예: 2025년 매출액 1000억 이상) 또는 공시 언급 키워드(예: 반도체 관련 기업)를 지원합니다.'
    candidates = list(repo.company_by_id)
    if keyword:
        candidates = find_companies_mentioning(db_path, keyword)
    output = []
    for cid in candidates:
        company = repo.company(cid)
        reason = []
        if keyword:
            reason.append(f'2025 사업보고서에 「{keyword}」 표현 존재 (실제 업종 확인은 별도 필요)')
        if cond:
            metric = repo.metric(cid, cond['metric'], cond['year'])
            if metric is None or not _passes(metric['value'], cond['op'], cond['threshold']):
                continue
            reason.append(f"{cond['year']}년 {cond['metric']} {metric['value']:,}원 [{metric['fs_div']}] / 조건 {cond['op']} {cond['threshold']:,}원")
        output.append({'corp_code': cid, 'corp_name': company['corp_name'],
                       'stock_code': company['stock_code'], 'reason': '; '.join(reason),
                       'url': company['report_url']})
    return output, None
