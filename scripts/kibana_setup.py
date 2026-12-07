"""Create the DART Insight Kibana dashboard (data views + visualizations) as code.

    python -m scripts.kibana_setup                     # http://localhost:5601
    python -m scripts.kibana_setup --kibana URL --export kibana/dart_dashboard.ndjson

Run scripts.index_es first. Objects use fixed IDs and are imported with overwrite,
so re-running updates the dashboard instead of duplicating it.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import requests

DASHBOARD_ID = 'dart-insight-dashboard'
DATA_VIEWS = {
    'dv-dart-companies': ('dart-companies', 'DART 기업 (100)', None),
    'dv-dart-sections': ('dart-sections', 'DART 사업보고서 원문 섹션', None),
    'dv-dart-finance': ('dart-finance', 'DART 재무제표 행', None),
    'dv-dart-rag-logs': ('dart-rag-logs', 'RAG 질의 로그 (모니터링)', '@timestamp'),
}


# --------------------------------------------------------------------------- #
# Aggregation-based visualization builders
# --------------------------------------------------------------------------- #
def agg(id_, type_, schema, **params):
    return {'id': str(id_), 'enabled': True, 'type': type_, 'schema': schema, 'params': params}


def count(id_=1, label=''):
    return agg(id_, 'count', 'metric', customLabel=label)


def terms(id_, field, size, schema='segment', order_by='1', order='desc', label=''):
    return agg(id_, 'terms', schema, field=field, size=size, order=order, orderBy=order_by,
               otherBucket=False, missingBucket=False, customLabel=label)


METRIC_PARAMS = {
    'addTooltip': True, 'addLegend': False, 'type': 'metric',
    'metric': {'percentageMode': False, 'useRanges': False, 'colorSchema': 'Green to Red',
               'metricColorMode': 'None', 'colorsRange': [{'from': 0, 'to': 10000}],
               'labels': {'show': True}, 'invertColors': False,
               'style': {'bgFill': '#000', 'bgColor': False, 'labelColor': False, 'subText': '',
                         'fontSize': 36}},
}


def xy_params(kind, horizontal=False, y_title='', mode='normal'):
    """Minimal-but-complete params for legacy histogram / horizontal_bar / line."""
    cat_pos, val_pos = ('left', 'bottom') if horizontal else ('bottom', 'left')
    return {
        'type': 'horizontal_bar' if horizontal else kind,
        'addTooltip': True, 'addLegend': True, 'legendPosition': 'right', 'addTimeMarker': False,
        'grid': {'categoryLines': False},
        'categoryAxes': [{'id': 'CategoryAxis-1', 'type': 'category', 'position': cat_pos,
                          'show': True, 'scale': {'type': 'linear'},
                          'labels': {'show': True, 'filter': not horizontal, 'truncate': 200,
                                     'rotate': 0}, 'title': {}}],
        'valueAxes': [{'id': 'ValueAxis-1', 'name': 'LeftAxis-1', 'type': 'value',
                       'position': val_pos, 'show': True,
                       'scale': {'type': 'linear', 'mode': 'normal'},
                       'labels': {'show': True, 'rotate': 0, 'filter': False, 'truncate': 100},
                       'title': {'text': y_title}}],
        'seriesParams': [{'show': True, 'type': 'line' if kind == 'line' else 'histogram',
                          'mode': mode, 'data': {'label': y_title, 'id': '1'},
                          'valueAxis': 'ValueAxis-1', 'drawLinesBetweenPoints': True,
                          'lineWidth': 2, 'showCircles': True, 'interpolate': 'linear'}],
        'labels': {'show': horizontal}, 'thresholdLine': {'show': False},
    }


PIE_PARAMS = {'type': 'pie', 'addTooltip': True, 'legendDisplay': 'show', 'legendPosition': 'right',
              'isDonut': True, 'distinctColors': True, 'nestedLegend': False,
              'labels': {'show': True, 'values': True, 'last_level': True, 'truncate': 100,
                         'valuesFormat': 'percent', 'position': 'default'}}

TABLE_PARAMS = {'perPage': 10, 'showPartialRows': False, 'showMetricsAtAllLevels': False,
                'showTotal': False, 'totalFunc': 'sum', 'percentageCol': '',
                'showToolbar': True, 'autoFitRowToContent': False}


def visualization(vid, title, vis_type, params, aggs, data_view, query=''):
    search = {'query': {'query': query, 'language': 'kuery'}, 'filter': [],
              'indexRefName': 'kibanaSavedObjectMeta.searchSourceJSON.index'}
    return {
        'id': vid, 'type': 'visualization',
        'attributes': {
            'title': title, 'description': '', 'uiStateJSON': '{}', 'version': 1,
            'visState': json.dumps({'title': title, 'type': vis_type, 'params': params,
                                    'aggs': aggs}, ensure_ascii=False),
            'kibanaSavedObjectMeta': {'searchSourceJSON': json.dumps(search, ensure_ascii=False)},
        },
        'references': [{'name': 'kibanaSavedObjectMeta.searchSourceJSON.index',
                        'type': 'index-pattern', 'id': data_view}],
    }


def markdown(vid, title, text):
    return {
        'id': vid, 'type': 'visualization',
        'attributes': {
            'title': title, 'description': '', 'uiStateJSON': '{}', 'version': 1,
            'visState': json.dumps({'title': title, 'type': 'markdown', 'aggs': [],
                                    'params': {'markdown': text, 'fontSize': 12,
                                               'openLinksInNewTab': True}},
                                   ensure_ascii=False),
            'kibanaSavedObjectMeta': {'searchSourceJSON': json.dumps(
                {'query': {'query': '', 'language': 'kuery'}, 'filter': []})},
        },
        'references': [],
    }


def build_objects():
    co, sec, fin, logs = 'dv-dart-companies', 'dv-dart-sections', 'dv-dart-finance', 'dv-dart-rag-logs'
    objs = []
    for vid, (pattern, name, time_field) in DATA_VIEWS.items():
        attrs = {'title': pattern, 'name': name}
        if time_field:
            attrs['timeFieldName'] = time_field
        objs.append({'id': vid, 'type': 'index-pattern', 'attributes': attrs, 'references': []})

    # (visualization, (x, y, w, h)) on Kibana's 48-column grid
    panels = [
        (markdown('v-intro', '소개', (
            '## DART Insight · 공시 데이터 & RAG 모니터링\n'
            'OpenDART 2025 사업보고서 **100개 기업**의 원문 섹션·재무제표를 Elasticsearch(nori 한국어 '
            '형태소 분석)에 색인했습니다. 아래쪽 **RAG 모니터링** 패널은 Streamlit 앱의 질의마다 '
            '기록되는 응답 시간·근거 수·근거 부족 거절 여부를 보여 줍니다.')),
         (0, 0, 48, 6)),
        (visualization('v-co-count', '색인 기업 수', 'metric', METRIC_PARAMS, [count('기업')], co),
         (0, 6, 12, 7)),
        (visualization('v-sec-count', '원문 섹션 수', 'metric', METRIC_PARAMS, [count('섹션')], sec),
         (12, 6, 12, 7)),
        (visualization('v-fin-count', '재무제표 행 수', 'metric', METRIC_PARAMS, [count('행')], fin),
         (24, 6, 12, 7)),
        (visualization('v-sec-chars', '원문 총 글자 수', 'metric', METRIC_PARAMS,
                       [agg(1, 'sum', 'metric', field='text_length', customLabel='글자')], sec),
         (36, 6, 12, 7)),
        (visualization('v-co-market', '시장 구분', 'pie', PIE_PARAMS,
                       [count(), terms(2, 'market', 5, label='시장')], co),
         (0, 13, 16, 14)),
        (visualization('v-co-industry', '업종(KSIC) 상위 10', 'horizontal_bar',
                       xy_params('histogram', horizontal=True, y_title='기업 수'),
                       [count(), terms(2, 'industry', 10, label='업종')], co),
         (16, 13, 32, 14)),
        (visualization('v-co-revenue', '2025 매출액 상위 10 (원)', 'horizontal_bar',
                       xy_params('histogram', horizontal=True, y_title='매출액'),
                       [agg(1, 'max', 'metric', field='revenue_2025', customLabel='매출액 2025 (원)'),
                        terms(2, 'corp_name', 10, label='기업')], co),
         (0, 27, 24, 16)),
        (visualization('v-co-table', '매출 상위 기업 지표', 'table', TABLE_PARAMS,
                       [agg(1, 'max', 'metric', field='revenue_2025', customLabel='매출액 2025'),
                        agg(3, 'max', 'metric', field='revenue_growth_pct', customLabel='매출 증감률 %'),
                        agg(4, 'max', 'metric', field='operating_margin_pct', customLabel='영업이익률 %'),
                        agg(5, 'max', 'metric', field='debt_ratio_pct', customLabel='부채비율 %'),
                        terms(2, 'corp_name', 15, schema='bucket', label='기업')], co),
         (24, 27, 24, 16)),
        (visualization('v-sec-chapter', '사업보고서 장(章)별 섹션 수', 'horizontal_bar',
                       xy_params('histogram', horizontal=True, y_title='섹션 수'),
                       [count(), terms(2, 'chapter', 12, label='장')], sec),
         (0, 43, 48, 14)),
        (markdown('v-mon-title', 'RAG 모니터링', (
            '### RAG 질의 모니터링 (`dart-rag-logs`)\n'
            '`.env`에 `ES_URL=http://localhost:9200`을 설정하면 질문·리포트마다 '
            '응답 시간(검색/생성 분리), 근거·인용 수, 근거 부족 거절, 오류가 기록됩니다.')),
         (0, 57, 48, 4)),
        (visualization('v-log-count', '질의 수', 'metric', METRIC_PARAMS, [count('질의')], logs),
         (0, 61, 12, 8)),
        (visualization('v-log-p95', '응답 시간 p95 (ms)', 'metric', METRIC_PARAMS,
                       [agg(1, 'percentiles', 'metric', field='latency_ms', percents=[95], customLabel='p95 ms')], logs),
         (12, 61, 12, 8)),
        (visualization('v-log-avg', '평균 응답 시간 (ms)', 'metric', METRIC_PARAMS,
                       [agg(1, 'avg', 'metric', field='latency_ms', customLabel='평균 ms')], logs),
         (24, 61, 12, 8)),
        (visualization('v-log-errors', '오류 수', 'metric', METRIC_PARAMS, [count('오류')], logs,
                       query='status : "error"'),
         (36, 61, 12, 8)),
        (visualization('v-log-latency', '응답 시간 추이 (검색 vs 생성, 평균 ms)', 'line',
                       xy_params('line', y_title='ms'),
                       [agg(1, 'avg', 'metric', field='retrieve_ms', customLabel='검색 retrieve'),
                        agg(3, 'avg', 'metric', field='generate_ms', customLabel='생성 generate'),
                        agg(2, 'date_histogram', 'segment', field='@timestamp', interval='auto',
                            min_doc_count=1, extended_bounds={})], logs),
         (0, 69, 32, 14)),
        (visualization('v-log-grounded', '근거 인용 여부', 'pie', PIE_PARAMS,
                       [count(), terms(2, 'grounded', 2, label='근거 인용')], logs),
         (32, 69, 16, 14)),
        (visualization('v-log-corp', '기업별 질의 수', 'horizontal_bar',
                       xy_params('histogram', horizontal=True, y_title='질의 수'),
                       [count(), terms(2, 'corp_name', 10, label='기업')], logs),
         (0, 83, 24, 14)),
        (visualization('v-log-kind', '질의 유형 · 상태', 'table', TABLE_PARAMS,
                       [count(), agg(3, 'avg', 'metric', field='evidence_count', customLabel='평균 근거 수'),
                        terms(2, 'kind', 5, schema='bucket', label='유형'),
                        terms(4, 'status', 5, schema='bucket', label='상태')], logs),
         (24, 83, 24, 14)),
    ]

    panel_json, refs = [], []
    for i, (vis, (x, y, w, h)) in enumerate(panels):
        objs.append(vis)
        panel_json.append({'panelIndex': str(i), 'gridData': {'x': x, 'y': y, 'w': w, 'h': h, 'i': str(i)},
                           'embeddableConfig': {}, 'panelRefName': f'panel_{i}', 'type': 'visualization'})
        refs.append({'name': f'panel_{i}', 'type': 'visualization', 'id': vis['id']})

    objs.append({
        'id': DASHBOARD_ID, 'type': 'dashboard',
        'attributes': {
            'title': 'DART Insight · 공시 데이터 & RAG 모니터링',
            'description': 'OpenDART 100개 기업 원문/재무 Elasticsearch 색인과 RAG 질의 모니터링',
            'panelsJSON': json.dumps(panel_json),
            'optionsJSON': json.dumps({'useMargins': True, 'syncColors': False, 'hidePanelTitles': False}),
            'timeRestore': True, 'timeFrom': 'now-7d', 'timeTo': 'now',
            'refreshInterval': {'pause': False, 'value': 30000},
            'kibanaSavedObjectMeta': {'searchSourceJSON': json.dumps(
                {'query': {'query': '', 'language': 'kuery'}, 'filter': []})},
        },
        'references': refs,
    })
    return objs


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--kibana', default='http://localhost:5601')
    ap.add_argument('--export', type=Path, default=Path('kibana/dart_dashboard.ndjson'),
                    help='saved-objects file written before import (re-importable from Kibana UI)')
    args = ap.parse_args()

    ndjson = '\n'.join(json.dumps(o, ensure_ascii=False) for o in build_objects()) + '\n'
    args.export.parent.mkdir(parents=True, exist_ok=True)
    args.export.write_text(ndjson, encoding='utf-8')

    r = requests.post(f'{args.kibana.rstrip("/")}/api/saved_objects/_import?overwrite=true',
                      headers={'kbn-xsrf': 'true'}, timeout=60,
                      files={'file': ('dart_dashboard.ndjson', ndjson.encode('utf-8'), 'application/ndjson')})
    r.raise_for_status()
    body = r.json()
    if not body.get('success'):
        raise SystemExit('Kibana import 실패: ' + json.dumps(body.get('errors'), ensure_ascii=False)[:1500])
    print(f"Kibana 객체 {body['successCount']}개 가져오기 완료 → {args.export}")
    print(f'대시보드: {args.kibana.rstrip("/")}/app/dashboards#/view/{DASHBOARD_ID}')


if __name__ == '__main__':
    main()
