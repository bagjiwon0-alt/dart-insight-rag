"""Exact citation mapping, independent of model framework."""
import re


def used_evidence(answer: str, evidence: list[dict]):
    cited_numbers = {int(n) for n in re.findall(r'\[근거\s+(\d+)\]', answer)}
    allowed = {e['number'] for e in evidence}
    unknown = cited_numbers - allowed
    if unknown:
        raise ValueError('답변에 검색 결과에 없는 근거 번호가 사용되었습니다.')
    return [entry for entry in evidence if entry['number'] in cited_numbers]
