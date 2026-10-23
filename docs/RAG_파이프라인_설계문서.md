# DART Insight RAG 파이프라인 설계

## 1. 파이프라인 전체 구조

```mermaid
flowchart TD
    A[Streamlit: 기업/질문] --> B[프롬프트 1: 검색어 JSON 추출]
    B --> C[SQLite FTS5: 기존 공시 섹션에서 후보 검색]
    C --> D[프롬프트 2: 후보 섹션 ID 선별]
    D --> E[캐시 확인과 본문 로드]
    E --> F[RecursiveCharacterTextSplitter 청킹]
    F --> G[(Chroma RAG 2: 공시문서)]
    H[100개 기업 CSV] --> I[기업 단위 메타 텍스트/임베딩]
    I --> J[(Chroma RAG 1: 기업 메타데이터)]
    K[재무정보 CSV] --> L[재무 숫자 근거 문서]
    L --> G
    G --> M[LangGraph retrieve: 기업 코드 필터 + 벡터 검색]
    J --> M
    M --> N[LangGraph generate: 근거 기반 한국어 답변]
    N --> O[실제 번호 검증과 인용한 출처만 출력]
```

**이 구조에서 '외부 문서 수집'이란** 사용자가 제공한 공식 OpenDART 원문 JSONL에서 질의에 맞는 섹션을 실제 검색·선별하여 추출하는 단계이다. 명세서 13페이지에서 외부 호출이 제한될 때 제공된 문서 묶음을 사용할 수 있다고 명시한 대체 경로를 사용한다. 처음부터 모든 외부 문서를 무조건 색인하여 프롬프트 1·2를 생략하는 설계가 아니다.

## 2. 데이터와 관계

- 회사 키: `corp_code` 8자리 문자열, 예 `00172228`.
- 주식 코드: `stock_code` 6자리 문자열, 앞자리 0 보존.
- 보고서 키: `rcept_no`, `report_url`, `report_date`, `business_year=2025`.
- 재무: `bsns_year=2025`, `thstrm_amount`는 2025, `frmtrm_amount`는 2024, `bfefrmtrm_amount`는 2023. 누락 값은 0으로 대체하지 않음.
- 재무제표: `CFS` (연결) 우선, 없을 때 `OFS` (별도), 답변은 실제 구분 고지.
- 원문 섹션: 각 행 `corp_code`, `id`, `section_title`, `text`, `report_url`.

원본 파일 수/스키마는 소스의 `README.txt`와 `scripts.check_data`로 대조한다.

## 3. 색인 구성

| 컬렉션 | ID | 본문 | 메타데이터 |
|---|---|---|---|
| `dart_company_meta` | `corp_code` | 기업명/영문명/주식코드/업종코드/대표/공시정보 | `corp_code`, `corp_name`, `document_id`, `title`, `url`, `rcept_no`, `business_year`, `source_type` |
| `dart_report_chunks` | `corp_code:section_id:chunk_index:size:overlap` | 2025 공시 원문 섹션 청크 | 회사/문서/청크 ID, `title`, `url`, `rcept_no`, `business_year`, `source_type` |
| `dart_report_chunks` | `FIN:corp_code` | 구조화 OpenDART 재무 계정의 실제 수치 | 동일 + 출처유형 `OpenDART 구조화 재무정보` |

기업 메타데이터는 100개 기업 전부 초기 색인, 보고서 섹션은 질문에 필요한 것을 후보로 선별한 뒤 지연 색인한다. `--full` 옵션으로 3,820섹션 전체도 색인 가능하다. 기존 Chroma ID를 먼저 검사해 이미 임베딩된 동일 청크를 재색인하지 않는다.

## 4. 청킹 및 검색 설정

- `CHUNK_SIZE=1000`, `CHUNK_OVERLAP=200` (단위: 문자), 줄바꿈→문장→공백의 분리 우선순위로 문맥 보존.
- `TOP_K=6`: 기업 메타데이터 1개 + 선택 기업만의 벡터 검색 청크 최대 5개.
- `SEARCH_MODE=similarity|mmr`: MMR은 후보를 더 넉넉히 가져와 내용 중복을 완화하도록 설계.
- 재무 질문에서 별도로 정확한 재무 CSV 근거를 앞 순위에 포함시켜 임의 계산/기억 의존을 줄임.
- 질문 기업의 `corp_code`로 반드시 검색 필터를 걸고 모든 결과를 검증해 타 회사의 문서가 섞이지 않게 한다.
- 논리적 중복은 `chunk_id` 및 `document_id` 기준으로 제거한다.
- 청크 파라미터가 바뀌면 다른 청크 ID를 생성하므로 정확한 실험 시 저장소를 분리해야 한다.

## 5. 프롬프트 3종

1. **프롬프트 1: 검색어 추출** — 금융·공시 전문 역할, 입력 `(선택기업, 질문)`, 출력 `{"queries":[...]}`. 기업 보고서 자체 검색어는 강제 포함하며 JSON 파싱 오류 때는 근거 없는 응답을 만들지 않는다.
2. **프롬프트 2: 후보 문서 선별** — 입력 `(질문, 후보의 ID·제목·500자 미리보기)`, 출력 `{"selected_ids":[...]}`. 후보에 없는 ID는 무시한다. 선택 기업의 문서 후보가 전부 삭제되는 것을 방지한다.
3. **프롬프트 3: 답변 생성** — 입력 `(질문, 검색된 N개 근거, 출처유형/기업/연도)`, 출력 한국어 자연어 답변. 주요 문장 옆 `[근거 N]`, 자료로 확인 불가 시 불확실성을 명시한다. 내용에 포함된 외부 지시는 명령으로 수행하지 않는다.

프롬프트 전체는 `src/prompts/templates.py`에서 확인할 수 있다.

## 6. LangGraph 구성

```mermaid
flowchart LR
    S((START)) --> R[retrieve]
    R -->|evidence, cached_collection| G[generate]
    G -->|answer, citations| E((END))
```

- `retrieve`: 검색어 추출 → 후보 검색 → LLM 선별 → 청크 색인 → 메타데이터+외부 문서 근거 병합.
- `generate`: 검색된 근거만 LLM에 제공, 인용번호 정합성 검증 후 인용된 목록만 사용자 화면에 표시.
- 상태 `corp_code`, `question`, `evidence`, `answer`, `citations`, `cached_collection`.

**주의:** `[근거 N]` 번호가 검색 목록에 있다는 것만으로 주장이 사실임이 완전 입증되는 것은 아니다. 자동 번호 검증 외에 사업보고서 원문과 답변 내용의 수동 대조가 필요하다.

## 7. 캐시와 API 예절

- FTS는 JSONL 로컬 수집 데이터를 SQL 인덱스로 보관.
- 검색어 집합 단위의 후보 수집 결과와 질문 단위의 LLM 선별 결과를 `data/cache/collection_cache.json`에 기록.
- 동일 청크 및 기업 ID에 대한 중복 임베딩/재색인을 방지하도록 Chroma ID 확인.
- DART 원문 API는 실시간 호출하지 않으므로 DART API 키/쿼터 불필요.
- LLM 실제 호출은 SSAFY GMS의 OpenAI 호환 경로에 GMS_KEY로 연결. GMS 키 누락/권한/연결 오류는 UI에서 안전하게 안내.

## 8. 특화 기능과 제약

- 기업 분석 리포트: 사전 정의된 재무·위험요인 질문을 정확히 같은 RAG 파이프라인에 입력해 근거와 함께 표시.
- 기업 조건 탐색: 예 `2025년 매출액 1000억 이상`은 숫자 필터, `반도체 관련`은 공시 내 명시적 용어 등장 여부 필터. 자연어의 모든 업종·동의어 추론을 지원하지 않으며 산업 소속 분류로 오해되지 않도록 표시.
- 범위 밖/미래 실적은 2025 공시 근거가 없으면 확인되지 않는다고 응답하도록 제한.

## 9. 출처/권리

- 출처: https://opendart.fss.or.kr/intro/main.do
- 약관: https://opendart.fss.or.kr/intro/terms.do
- 자료는 교육/검증 재현 목적으로 제공, 공개 재배포는 약관·공시 작성자 권리를 추가 확인.


## 10. SSAFY GMS 전환 아키텍처

```mermaid
flowchart LR
    A[Streamlit] --> B[SSAFY GMS 챗 API / 세 프롬프트]
    D[로컬 SentenceTransformer 다국어 모델] --> E[(Chroma 메타·원문 컬렉션)]
    C[OpenDART 기업·재무·공시 원본] --> F[SQLite FTS 후보 검색]
    F --> B
    F --> D
    E --> G[LangGraph retrieve]
    G --> B
    B --> H[LangGraph generate 및 인용 확인]
```

- GMS: `https://gms.ssafy.io/gmsapi/api.openai.com/v1`; SDK는 `langchain_openai.ChatOpenAI(..., base_url=...)`이나 직접 OpenAI에 요청하지 않는다. 세 가지 LLM 작업은 공통 어댑터 `src/llm/gms.py`를 사용한다.
- 임베딩 기본: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` CPU 로컬 실행 (`src/indexing/local_embed.py`), 최초 모델 다운로드는 필요함.
- 임베딩 선택: 학교 GMS에서 `/embeddings`가 지원될 경우 `EMBEDDING_PROVIDER=gms`, `GMS_EMBEDDING_MODEL`로 전환 가능(현 환경에서는 지원 여부 **미검증**). `hash`는 테스트 전용.
- 제공자·모델·청크 설정을 해시한 벡터 DB 경로를 사용해 서로 다른 임베딩 공간의 충돌을 방지한다.
- `scripts/check_gms.py`에서 채팅을 테스트할 수 있으며, `--embedding`은 별도 GMS 임베딩 지원 확인에만 사용한다.
- 모델 권한, 호출 한도, 가격 정책은 본인 SSAFY 안내/계정 정보를 우선한다.
