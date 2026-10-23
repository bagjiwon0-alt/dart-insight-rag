"""DART Insight: sourced Korean financial RAG service (SSAFY AI Core 2)."""
import streamlit as st
from src.config import Settings
from src.data.repository import DataRepository, won_display
from src.data.section_index import build_section_index
from src.services.explore import explore
from src.services.report import make_report

st.set_page_config(page_title='DART Insight | 공시로 답하는 AI', page_icon='📊', layout='wide')
st.markdown('''<style>
.block-container {padding-top:1.3rem;max-width:1250px}
h1,h2,h3 {letter-spacing:-.025em}
[data-testid="stMetricValue"] {font-size:1.48rem}
.small-label {color:#657081;font-size:.9rem;margin-top:-.3rem}
.notice {border-left:3px solid #1766b1;padding:.7rem 1rem;background:#eef5fc;color:#233952;border-radius:4px}
</style>''', unsafe_allow_html=True)

s = Settings()

@st.cache_resource(show_spinner='기업 데이터와 재무정보 불러오는 중...')
def get_repo():
    return DataRepository(s.raw_dir)

@st.cache_resource(show_spinner='원문 검색 인덱스 준비 중...')
def get_local_index():
    return build_section_index(s.raw_dir/'report_sections_100.jsonl', s.sql_path)

@st.cache_resource(show_spinner='Vector DB 연결 중...')
def get_rag_services(provider, model_name, chunk_size, overlap, key_set):
    from src.indexing.vector import create_stores
    from src.rag.graph import RagPipeline
    from src.services.collector import Collector
    from src.llm.gms import create_gms_chat
    from src.indexing.vector import index_metadata
    r = get_repo()
    meta, docs = create_stores(s)
    if meta._collection.count() < len(r.companies):
        raise RuntimeError('기업 메타데이터가 색인되지 않았습니다. python -m scripts.build_index를 실행하세요.')
    chat = create_gms_chat(s)
    collector = Collector(s, s.sql_path, model=chat)
    return RagPipeline(r, s, meta, docs, chat, collector), meta, docs

try:
    repo = get_repo()
except Exception:
    st.error('원본 데이터가 없습니다. data/raw의 7개 파일을 확인해 주세요.')
    st.stop()

st.sidebar.title('📊 DART Insight')
st.sidebar.caption('공시 근거 기반 기업·재무 분석')
options = dict(repo.names())
if 'selected_corp' not in st.session_state:
    st.session_state.selected_corp = next(iter(options))
if 'navigation_requested' in st.session_state:
    target = st.session_state.pop('navigation_requested')
    st.session_state.selected_corp = target
    st.session_state.company_selector = target
if 'company_selector' not in st.session_state:
    st.session_state.company_selector = st.session_state.selected_corp
def sync_company():
    st.session_state.selected_corp = st.session_state.company_selector
selected = st.sidebar.selectbox('분석 기업', list(options.keys()),
    format_func=lambda x: options[x], key='company_selector', on_change=sync_company)
c = repo.company(selected)
st.sidebar.metric('수집된 기업', f'{len(repo.companies)}개')
st.sidebar.caption('기준: 2025 사업보고서 / 2023~2025 비교 가능한 계정')
st.sidebar.caption(f"접수일: {c['report_date']} | OpenDART")

if not s.gms_key:
    st.sidebar.warning('GMS_KEY 미설정: 데이터/재무 탐색은 가능하며 GMS AI Q&A는 비활성화됩니다.')
else:
    st.sidebar.success('SSAFY GMS 키 설정됨 (실제 통신 성공 여부는 별도 확인)')

st.title('기업의 숫자와 공시를, 근거로 확인하세요.')
st.markdown('''<div class="notice">본 서비스는 교육용 공시 분석 도구이며 투자·금융 전문가의 조언을 대신하지 않습니다.
데이터는 제공된 2025년 사업보고서에 한정되며 현재 상황과 다를 수 있습니다.</div>''', unsafe_allow_html=True)
st.write('')

left, right = st.columns([3, 1])
with left:
    st.subheader(f"{c['corp_name']} · {c['stock_code']}")
    st.caption(f"영문명: {c['corp_eng_name']} · 업종분류코드: {c['induty_code']} (업종명 아님) · 기업코드: {selected}")
with right:
    st.link_button('DART 원문 열기 ↗', c['report_url'], use_container_width=True)

st.subheader('공시 재무 요약 · 2025년')
cols = st.columns(4)
for col, metric in zip(cols, ('매출액','영업이익','자산총계','부채총계')):
    item = repo.metric(selected, metric, 2025)
    previous = repo.metric(selected, metric, 2024)
    diff = None
    if item and previous and previous['value'] != 0 and item['fs_div'] == previous['fs_div']:
        diff = (item['value'] - previous['value'])/abs(previous['value'])*100
    col.metric(metric, won_display(item['value']) if item else '자료 없음',
        delta=f"전년 대비 {diff:+.1f}%" if diff is not None else None)
st.caption('금액 단위: KRW → 억 원 환산. 연결재무제표(CFS) 우선, 없으면 별도재무제표(OFS). 공시 원문과 대조하세요.')

tab_chat, tab_explore, tab_report, tab_data = st.tabs(['💬 공시 근거 Q&A', '🔎 조건으로 기업 탐색', '🧾 분석 리포트', '📁 데이터/검증'])


def show_citations(cites):
    if not cites:
        st.info('답변에 인용된 근거가 없습니다. 출처가 확인되지 않은 내용을 근거로 사용하지 마세요.')
        return
    with st.expander(f'근거 자료 확인 · {len(cites)}개', expanded=True):
        for e in cites:
            md = e['metadata']
            st.markdown(f"**[근거 {e['number']}] {md.get('title', '자료')}**")
            st.caption(f"{md.get('source_type', '')} | {md.get('corp_name','')} | {md.get('business_year','')}년 | 접수번호 {md.get('rcept_no','')}")
            url = md.get('url','')
            if url.startswith('https://dart.fss.or.kr/'):
                st.markdown(f'[OpenDART 원문 보기]({url})')
            st.code(e['text'][:1800], language=None)


def run_ai(question, *, report=False):
    if not s.gms_key:
        st.warning('AI 실행에는 SSAFY GMS 키가 필요합니다. .env.example을 복사해 .env의 GMS_KEY를 설정하세요.')
        return None
    try:
        with st.status('공시 후보 수집 → 선별 → 색인 → 근거 검색 → AI 답변 생성 중', expanded=True) as status:
            st.write('사업보고서 검색 및 후보 선별을 수행합니다.')
            pipeline, meta, docs = get_rag_services(s.embed_provider, s.chat_model,s.chunk_size,s.chunk_overlap, bool(s.gms_key))
            response = make_report(pipeline, selected) if report else pipeline.ask(selected, question)
            status.update(label='공시 근거 검색과 답변 생성을 완료했습니다.',state='complete')
        return response
    except (RuntimeError, ValueError, ImportError) as exc:
        st.error('처리를 완료하지 못했습니다. 색인/설정과 터미널 로그를 확인하세요. 오류 종류: '+type(exc).__name__)
    except Exception:
        st.error('GMS 호출 또는 색인 과정에서 문제가 발생했습니다. GMS 키·모델 권한·인터넷·로컬 임베딩 다운로드를 확인하세요.')
    return None

with tab_chat:
    if 'chat_by_corp' not in st.session_state:
        st.session_state.chat_by_corp = {}
    history = st.session_state.chat_by_corp.setdefault(selected, [])
    for item in history:
        with st.chat_message(item['role']):
            st.markdown(item['content'])
            if item.get('citations'):
                show_citations(item['citations'])
    question = st.chat_input('예: 2025년 매출액과 2024년 대비 변화는?', disabled=not s.gms_key)
    if question:
        history.append({'role':'user','content':question})
        with st.chat_message('user'):
            st.markdown(question)
        with st.chat_message('assistant'):
            response = run_ai(question)
            if response:
                st.markdown(response['answer'])
                show_citations(response.get('citations', []))
                history.append({'role':'assistant', 'content':response['answer'],
                                'citations':response.get('citations', [])})
    if st.button('이 기업의 대화 기록 지우기', key='clear-chat'):
        st.session_state.chat_by_corp[selected] = []
        st.rerun()

with tab_explore:
    st.markdown('**자연어 조건으로 공시 데이터에서 직접 기업을 찾습니다.** 조건 충족 여부는 실제 숫자 및 원문 문자열로 검증합니다.')
    prompt = st.text_input('기업 탐색 조건', placeholder='2025년 매출액 1000억 이상인 기업 / 반도체 관련 기업', key='filter-query')
    if st.button('조건 탐색 실행', type='primary'):
        if not prompt.strip():
            st.warning('조건을 입력해 주세요.')
        else:
            try:
                with st.spinner('사업보고서 원문 조건 확인 중...'):
                    get_local_index()
                    matches, notice = explore(repo, s.sql_path, prompt)
                if notice:
                    st.info(notice)
                st.caption(f'실제 조건을 만족한 기업: {len(matches)}개 (수집한 100개 기업 안에서만 검색)')
                st.session_state['explore_results'] = matches
            except Exception:
                st.error('검색 인덱스를 준비할 수 없습니다. python -m scripts.prepare_data를 실행해 주세요.')
    for hit in st.session_state.get('explore_results', []):
        with st.container(border=True):
            a,b = st.columns([4, 1])
            a.markdown(f"**{hit['corp_name']}**")
            a.caption(hit['reason'])
            if b.button('기업 선택 →',key='pick-'+hit['corp_code']):
                st.session_state.navigation_requested = hit['corp_code']
                st.rerun()

with tab_report:
    st.markdown('**기업 개요 · 전년 대비 주요 재무지표 · 공시상 위험요인**을 근거 번호와 함께 분석합니다.')
    if st.button('공시 근거 기반 리포트 생성', type='primary',disabled=not s.gms_key):
        response = run_ai('',report=True)
        if response:
            st.session_state['last_report'] = (selected, response)
    saved = st.session_state.get('last_report')
    if saved and saved[0] == selected:
        st.markdown(saved[1]['answer'])
        show_citations(saved[1].get('citations', []))
        st.download_button('분석 텍스트 저장', data=saved[1]['answer'], file_name=f'DARTInsight_{c["corp_name"]}.txt')

with tab_data:
    st.markdown('**데이터 출처 및 사용 범위**')
    st.write(f'선택 기업: {c["corp_name"]} · 2025 사업보고서 · 접수번호 {c["rcept_no"]}')
    st.markdown(f"[DART 원문에서 확인하기]({c['report_url']})")
    st.write('100개 기업 / 재무정보 2,635행 / 사업보고서 3,820개 섹션 (원본 섹션은 임베딩 청크가 아님)')
    st.caption('검색 가능한 문서는 질문 시 선택·청킹·색인하며, 기본 색인은 기업 메타데이터 100개입니다.')
    try:
        st.write('현재 임베딩 방식: '+s.embed_provider + (' (로컬 다국어 의미 검색)' if s.embed_provider == 'local' else ''))
        st.write('AI 호출 경로: SSAFY GMS (직접 OpenAI 호출 없음)')
        st.write('검색 방식: '+s.search_mode+' · Top-k: '+str(s.top_k))
        if s.gms_key:
            _, meta, docs = get_rag_services(s.embed_provider,s.chat_model,s.chunk_size,s.chunk_overlap, bool(s.gms_key))
            st.write(f'Chroma 기업 메타데이터: {meta._collection.count()}건 · 문서 청크: {docs._collection.count()}건')
    except Exception:
        st.info('Vector DB를 아직 점검하지 못했습니다. README 실행 절차를 확인해 주세요.')
