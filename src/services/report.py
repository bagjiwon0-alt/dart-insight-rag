"""Financial disclosure report: uses RAG graph, with evidence and no independent guesses."""
REPORT_QUESTION = ('선택 기업에 대해 (1) 주요 사업 개요 (2) 2025년과 2024년 매출액·영업이익 비교 '
                   '(3) 공시에서 확인되는 주요 위험요인을 작성해 줘. 확인되지 않는 부분은 '
                   '확인되지 않는다고 명시하고 각 주요 문장에 [근거 N]을 붙여 줘.')


def make_report(pipeline, corp_code):
    return pipeline.ask(corp_code, REPORT_QUESTION, kind='report')
