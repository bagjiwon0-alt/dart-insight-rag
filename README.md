# DART Insight — SSAFY GMS + OpenDART 데이터 수집·색인·공시 RAG

**SSAFY AI 코어 프로젝트 2회차 / RAG 기반 금융 도메인 지식 서비스**

실제 OpenDART 사업보고서(2025년 기준) 기업 100개, 재무 데이터 2,635행, 보고서 원문 섹션 3,820건을 활용하는 Streamlit + LangGraph + ChromaDB 서비스입니다. 검색어 추출 → 후보 문서 선택 → 문서 청킹/색인 → 기업별 벡터 검색 → 근거 번호가 붙은 AI 답변을 제공합니다.

**핵심 변경:** 기존 OpenAI 직접 호출을 모두 제거했습니다. 이제 **SSAFY GMS**가 검색어 추출·문서 후보 선별·최종 답변 생성을 수행합니다. **`OPENAI_API_KEY`는 사용하지 않습니다.**

> GMS 주소는 `https://gms.ssafy.io/gmsapi/api.openai.com/v1`이며 OpenAI *호환 프로토콜*을 사용합니다. `langchain_openai`, `openai` 라이브러리 이름이 남아 있는 것은 **GMS 호환 요청을 보내는 SDK**이기 때문입니다. 모든 LLM/선택적 GMS 임베딩에는 `base_url=GMS_BASE_URL`을 명시합니다. `https://api.openai.com/v1`로 직접 연결하지 않습니다.
>
> **GMS는 학교가 발급하는 별도의 키**입니다. 이전에 사용한 DART 키는 OpenDART용이므로 `GMS_KEY`에 복사하면 인증이 실패합니다. SSAFY에서 받은 실제 GMS 키만 사용하세요.

## 0. 새로 통합된 OpenDART 데이터 수집 코드 (공식 명세서 22쪽 제출 요구사항)

이 최종본에는 기존 100개 기업 공시 데이터를 만든 실제 수집 프로그램을 통합했습니다. **수집 모듈과 RAG 앱은 독립적으로 실행**되며, 기존 데이터로 서비스하기 위해 새로 DART API를 호출할 필요는 없습니다.

| 작업 | 실행 파일 | 비고 |
|---|---|---|
| 원본 API 수집 | `scripts/collection/bulk_collect.py`, `dart_utils.py` | 공시 목록/보고서 원문/기업개황/재무, 재시도·체크포인트 |
| 기존 100개 수집 결과 복원 | `scripts/collection/bootstrap_existing.py` | 100개 기업 자료 재요청 없이 오프라인 복원 |
| RAG 입력 포맷으로 내보내기 | `scripts/collection/export_snapshot.py` | 100개 모두 완료 여부·기업/원문 연결 검사 |
| 원문 검색 준비 | `scripts/prepare_data.py` | FTS 인덱스 및 데이터 정합성 검사 |
| 벡터 색인 | `scripts/build_index.py` | ChromaDB 기업/문서 색인 |

Git Bash 터미널에서 직접 확인하는 명령어 (프로젝트 루트 `DART_Insight`):

```bash
python -m scripts.collection.bootstrap_existing
python -m scripts.collection.bulk_collect --target 100 --status
python -m scripts.collection.export_snapshot
```

위 **세 명령은 기존 스냅샷을 복원·검사**하며, DART 서버에 새로 접속하지 않습니다. 실제 OpenDART API로 새 자료를 수집하려면 루트 `.env`의 `DART_API_KEY`에 본인의 OpenDART 키를 직접 설정하고 다음을 실행하세요.

```bash
python -m scripts.collection.bulk_collect --target 150 --list-only
python -m scripts.collection.bulk_collect --target 150 --max-new 10
```

API 키는 어떤 파일이나 제출 ZIP에도 하드코딩하지 않습니다. 출처·필드·체크포인트·재출력 설명은 `scripts/collection/README.md`와 `docs/데이터수집_재현_설계.md`를 참고하세요. **이 환경에서는 신규 실제 OpenDART API 호출 자체는 검증하지 않았습니다.**

## 1. 설치 및 실행 (Windows · VS Code · Git Bash 권장 / PowerShell 가능)

**Git Bash 사용자는 아래 명령어로 기존과 같이 실행하세요.**

```bash
py -3.12 -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
cp .env.example .env
# VS Code에서 .env를 열어 GMS_KEY를 직접 입력(새 수집 시 DART_API_KEY도 입력)
python -m scripts.check_gms
python -m scripts.prepare_data
python -m scripts.build_index
python -m streamlit run app.py
```

**PowerShell 명령어도 아래에 유지했습니다.**

압축을 풀고 VS Code에서 `DART_Insight` 폴더를 연 뒤 **터미널 → 새 터미널**에서 아래 명령을 순서대로 입력하세요.

### ① Python 3.12 환경 구성

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

기존 프로젝트의 `.venv`는 새로운 ZIP에 포함하지 않습니다. 기존 폴더를 덮어쓴 경우에도 새 requirements를 설치해 주세요. `sentence-transformers`가 설치될 때 의존 패키지 용량이 클 수 있으며 처음 **로컬 임베딩** 사용 시 Hugging Face에서 다국어 임베딩 모델을 다운로드합니다(최초 1회, 인터넷 필요). 서버가 아닌 자신의 PC에서 임베딩을 생성합니다.

### ② `.env` 생성 및 SSAFY GMS 키 설정

```powershell
Copy-Item .env.example .env
notepad .env
```

열린 파일에서 **직접 발급받은 SSAFY GMS 키**를 설정합니다. 새 데이터를 실제 수집할 때에만 `DART_API_KEY`도 설정합니다. 예시는 실제 키가 아닙니다.

```dotenv
GMS_KEY=여기에_실제_SSAFY_GMS_키
GMS_BASE_URL=https://gms.ssafy.io/gmsapi/api.openai.com/v1
GMS_CHAT_MODEL=gpt-4.1
EMBEDDING_PROVIDER=local
LOCAL_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
```

- `GMS_CHAT_MODEL`은 **계정에 실제 허용된 모델 ID**로 수정할 수 있습니다. 위 모델은 시작점일 뿐 계정별 허용은 보장되지 않습니다.
- **이미 포함된 기업 100개로 앱을 사용한다면 DART 키는 넣을 필요가 없습니다.** OpenDART API로 신규 수집하려면 `DART_API_KEY`가 필요합니다.
- 이전에 설정했던 `OPENAI_API_KEY`는 사용하지 않습니다. `OPENAI_BASE_URL`도 사용하지 않습니다.
- `.env`는 제출 ZIP에 포함하지 않고, 절대 다른 사람에게 키 전체를 보내지 마세요.

### ③ GMS 실제 채팅 호출 확인 (인터넷·GMS 키 필요)

```powershell
.\.venv\Scripts\python.exe -m scripts.check_gms
```

**성공 기대 출력:** `성공: SSAFY GMS 실제 채팅 모델 요청 성공`

실패 시 `GMS_KEY`, `GMS_CHAT_MODEL`, SSAFY 네트워크/권한 여부를 확인하세요. 401은 보통 키/인증, 403은 권한, 404/400은 주소·모델 또는 지원 기능 관련 문제일 수 있습니다. 실제 오류 내용에 따라 구분해야 하므로 해당 상태코드를 단정하지 마세요. 이 진단 프로그램은 키 값이나 원문 에러 메시지를 출력하지 않습니다.

### ④ 원문 검색 데이터 준비 및 Chroma 기업 100개 색인

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_data
.\.venv\Scripts\python.exe -m scripts.build_index
```

기대 결과: `company_count=100, finance_rows=2635, section_count=3820, error_count=0`, 그리고 `기업 메타데이터 색인: 100 / 원본 기업: 100`.

- 기본 모드 `EMBEDDING_PROVIDER=local`은 **실제 다국어 의미 임베딩**을 생성합니다. OpenAI 결제나 GMS 임베딩 API를 사용하지 않습니다.
- **최초 색인 시 모델 파일을 다운로드하고 로딩**하므로 처음에는 시간이 걸릴 수 있습니다. 학교망에서 Hugging Face가 차단된 경우 개인 핫스팟/인터넷 허용 환경 등에서 모델을 사전 다운로드하거나 아래 GMS 임베딩 선택지를 검토하세요.
- 기본 `build_index`는 기업 **100건만 선색인**하고, 사업보고서 본문은 질문 시 필요한 섹션을 선별하여 청킹/색인합니다. 3,820개는 원본 섹션 건수이지 임베딩된 청크 건수가 아닙니다.
- 같은 인덱스를 반복 실행해도 이미 저장된 기업 ID는 **재임베딩하지 않습니다**.

### ⑤ Streamlit 실행

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

브라우저에서 http://localhost:8501 를 엽니다. 기업을 선택하여 **공시 Q&A**, **조건 기반 기업 탐색**, **분석 리포트**를 확인합니다.

예시 질문: `엔케이의 2025년 매출액과 영업이익을 2024년과 비교하고 근거를 알려줘.`

### ⑥ 자동 테스트 및 보안 검사

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.security_audit
```

## 2. 왜 임베딩을 기본적으로 로컬에서 하나요?

SSAFY GMS의 **채팅 API 호환 경로**는 공개 SSAFY 관련 구현 예시에서 확인했으나, **SSAFY 계정의 `/embeddings` 지원 여부는 독립적으로 확인하지 못했습니다**. 따라서 처음부터 GMS 임베딩이 가능하다고 가정하면 `build_index`에서 다시 오류가 날 수 있습니다.

| 설정 | LLM (프롬프트 1·2·3) | Chroma 임베딩 | 용도 |
|---|---|---|---|
| `EMBEDDING_PROVIDER=local` **기본/권장** | SSAFY GMS | CPU 로컬 다국어 SentenceTransformer | 실제 의미 검색 RAG |
| `EMBEDDING_PROVIDER=gms` **선택** | SSAFY GMS | SSAFY GMS의 `/embeddings` | 계정이 임베딩을 제공하는 경우에만 |
| `EMBEDDING_PROVIDER=hash` **테스트 전용** | SSAFY GMS | 간이 해싱 벡터 | 설치·구조 시험만, 의미 검색 품질을 보증하지 않음 |

GMS 임베딩 지원을 직접 확인하려면 다음 명령을 실행하세요.

```powershell
.\.venv\Scripts\python.exe -m scripts.check_gms --embedding
```

성공한 경우에만 `.env`를 `EMBEDDING_PROVIDER=gms`로 전환하세요. `GMS_EMBEDDING_MODEL`도 실제 허용된 모델로 지정합니다. **GMS 임베딩이 지원되지 않는다면 기본 `local`을 유지하세요.** 모델/임베딩 방식·청크 조건이 바뀌면 Chroma 인덱스 디렉터리가 달라져 벡터 차원이 충돌하지 않습니다. 새로운 설정에서는 다시 `build_index`해야 합니다.

`hash` 방식은 진짜 의미 임베딩이 아니므로 공식 RAG 의미 검색 검증에 사용하지 마세요.

## 3. 데이터 및 공시 근거

| 데이터 | 수량 | 위치 |
|---|---:|---|
| 기업 기본정보 | 100기업 | `data/raw/companies_enriched_100.csv` |
| 사업보고서 | 100건 | `data/raw/annual_reports_2025_100.csv` |
| 2025 보고서 재무정보 | 2,635행 | `data/raw/finance_2025_100.csv` |
| 보고서 원문 | 3,820개 섹션 | `data/raw/report_sections_100.jsonl` |

기업별 고유번호 `corp_code`, 공시 접수번호 `rcept_no`로 원문·재무·기업 개황을 연결합니다. 사용자가 지정한 기업을 벗어난 근거는 검색 필터로 차단하고, 재무는 CFS를 우선하되 원본 계정/연도를 명시합니다. 공시에서 확인되지 않는 내용은 추정하지 않도록 프롬프트를 제약합니다.

## 4. 동작 과정

1. **기업 선택:** 100개 중 기업 하나를 선택하고 공시 기반 재무 요약 확인
2. **GMS 검색어 추출 (프롬프트 1):** 기업과 질문에서 검색 질의 JSON 생성
3. **원문 후보 검색:** 제공된 보고서 JSONL의 SQLite FTS5에서 기업별 섹션 후보 검색
4. **GMS 문서 선별 (프롬프트 2):** 후보 ID를 JSON으로 선택, 선택 기업의 본문 보장, 검색 캐시 적용
5. **Chroma 문서 색인 (RAG 2):** 지연 청킹 및 기존 ID 중복 방지; 메타데이터 컬렉션(RAG 1)과 분리
6. **LangGraph retrieve/generate:** 두 컬렉션 근거 통합, 기업 필터, Top-k/MMR 등 검색 적용
7. **GMS 근거 생성 (프롬프트 3):** 실제 문서 근거로만 답변 생성, `[근거 N]` 인용 번호 대조 및 원문 링크 표시
8. **특화 기능:** 재무 조건 탐색·근거 기반 기업 분석 리포트·회사별 대화 분리

## 5. 주요 설정

| 변수 | 기본값 | 내용 |
|---|---|---|
| `GMS_KEY` | 비어 있음 | SSAFY 발급 GMS 키, 필수(LLM 호출) |
| `GMS_BASE_URL` | SSAFY GMS 호환 주소 | 모든 GMS LLM 호출 라우팅 |
| `GMS_CHAT_MODEL` | `gpt-4.1` (.env.example) | GMS 계정 허용 모델명으로 변경 가능 |
| `EMBEDDING_PROVIDER` | `local` | `local`, `gms`, `hash` |
| `LOCAL_EMBEDDING_MODEL` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 로컬 CPU 모델 |
| `GMS_EMBEDDING_MODEL` | `text-embedding-3-small` | **GMS에서 지원될 때만** 사용 |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `1000` / `200` | 문서 청킹 단위(문자) |
| `TOP_K` | `6` | 메타데이터 1 + 문서 5 등 검색 근거 수 |
| `SEARCH_MODE` | `similarity` | `similarity` 또는 `mmr` |
| `CANDIDATE_COUNT` / `SELECT_COUNT` | `12` / `4` | 후보 개수 / LLM 선별 개수 |

`GMS_CHAT_MODEL`은 수업의 GMS 가이드에 표시된 **지원 모델**로 바꿔야 할 수 있습니다.

## 6. 검증 및 심화 기능

```powershell
.\.venv\Scripts\python.exe -m scripts.compare_retrievers --corp-code 00172228 --query "엔케이 위험요인"
.\.venv\Scripts\python.exe -m scripts.evaluate_rag
```

- `compare_retrievers`: 이미 질문 후 문서 청크가 생긴 상태에서 similarity vs MMR 검색 근거 비교
- `evaluate_rag`: GMS 실제 호출을 통한 RAG 적용 전/후 답변 비교. 학생 GMS 이용량을 소모할 수 있으며 실행되지 않은 결과를 생성하지 않습니다.
- 검증 보고서의 상태는 **작업 당시 검증한 것과 미검증 상태**를 구별합니다. 로컬 오프라인 테스트 통과가 GMS 서버 접속이나 Streamlit 화면 성공을 의미하지 않습니다.
- 공식 제출 전 실제 화면 캡처, 상호 검증, GMS 통합 호출 성공을 직접 수행하세요.

## 6-1. Elasticsearch 색인 · Kibana 대시보드 · RAG 모니터링 (선택)

기본 앱은 Elasticsearch 없이 동작합니다. 아래는 공시 원문 전문 검색과 운영 모니터링을 위한 **선택 기능**입니다.

| 구성 | 파일 | 내용 |
|---|---|---|
| 색인 | `scripts/index_es.py` | `dart-sections`(원문 3,820섹션, nori 한국어 형태소 분석) · `dart-finance`(재무 2,635행, 금액 long) · `dart-companies`(100개 기업 2025/2024 핵심 지표, 매출 증감률·영업이익률·부채비율) |
| 모니터링 | `src/elastic/es.py`, `src/rag/graph.py` | 질의마다 전체/검색/생성 응답 시간, 근거·인용 수, 근거 부족 거절, 오류 유형을 `dart-rag-logs`에 기록. `ES_URL`이 없으면 아무것도 전송하지 않으며, 로깅 실패가 답변을 막지 않음 |
| 대시보드 | `scripts/kibana_setup.py` → `kibana/dart_dashboard.ndjson` | 데이터 뷰 4개 + 시각화 17개 + 대시보드를 코드로 생성(고정 ID, 재실행 시 덮어쓰기) |
| 설치·실행 | `infra/elastic/install-elastic.ps1`, `start-elastic.ps1`, `config/` | 공식 Windows zip 다운로드 → SHA-512 검증 → 압축 해제 → 설정 적용 → nori 설치. 재실행해도 안전(완료 단계는 건너뜀) |

Elasticsearch·Kibana 9.5.7 프로그램(약 1.1GB)은 **저장소 밖** `C:\SSAFY\elastic`에 설치되고, 저장소에는 설정과 스크립트만 둡니다. 설정은 보안을 끈 **localhost 전용 개발 설정**이므로 네트워크에 노출되는 환경에서는 쓰지 마세요.

PowerShell (프로젝트 루트):

```powershell
# 1) 최초 1회 설치 (다른 위치: -InstallDir D:\elastic)
powershell -ExecutionPolicy Bypass -File infra\elastic\install-elastic.ps1
# 2) 실행: 창 두 개가 열리며 Kibana 준비까지 1~2분
powershell -ExecutionPolicy Bypass -File infra\elastic\start-elastic.ps1
# 3) 색인 (약 20초) → 대시보드 생성
python -m scripts.index_es
python -m scripts.kibana_setup
# 4) .env 에 ES_URL=http://localhost:9200 설정 후 앱 실행 → 질의 로그 수집
python -m streamlit run app.py
```

대시보드: http://localhost:5601/app/dashboards#/view/dart-insight-dashboard (캡처: `docs/screenshots/10_Kibana_대시보드.png`)

## 7. 대표적인 오류 해결

| 증상 | 확인할 점 |
|---|---|
| `401 AuthenticationError` | `GMS_KEY`가 **SSAFY 발급 키**인지 확인. DART 키 입력 금지 |
| 모델 미지원/404/403 | `GMS_CHAT_MODEL`과 본인 GMS 사용 권한/학교 가이드 확인 |
| `No module named sentence_transformers` | `pip install -r requirements.txt`를 실행한 가상환경이 맞는지 확인 |
| 로컬 모델 다운로드 오류 | 처음 한 번 Hugging Face 연결 필요. 학교망 제한/프록시 점검 |
| `build_index`가 메타 100을 못 채움 | `.env`의 임베딩 방식과 기존 인덱스 경로, 다운로드 오류 확인 |
| GMS embeddings 실패 | 기본 `EMBEDDING_PROVIDER=local`을 사용하고 다시 색인 |
| 현재 3,820 원문 섹션인데 청크 0 | 기본 지연 색인 모드에서는 **정상**: 질문 실행 후 증가 |
| 모델/공급자를 바꿨는데 기존 색인 조회 불가 | 바뀐 임베딩 공간은 분리됨. 같은 설정으로 `build_index` 다시 실행 |

## 8. 제출·보안·한계

- 민감정보 `.env`, GMS/DART 키, 로컬 임베딩 모델 캐시, Chroma/SQLite DB 및 사용자 대화는 ZIP에 넣지 않았습니다. `scripts/collection/` 아래에는 데이터 수집 소스와 시드/상장기업 입력자료만 포함합니다. 단계별 다운로드/체크포인트는 별도로 재생성 가능합니다.
- 원본 공시에는 금융정보가 있으며 투자·금융 전문가의 조언을 대신하지 않습니다.
- OpenDART: https://opendart.fss.or.kr/intro/main.do · 약관: https://opendart.fss.or.kr/intro/terms.do
- 원문 공개 재배포 조건과 모델 사용 권한을 확인한 후에만 공개 배포하세요.
- SSAFY GMS는 이용 권한·모델/엔드포인트 허용 정책이 바뀔 수 있으며, **제작 환경에는 유효한 GMS 키와 외부 LLM 접근 권한이 없어 실제 연결 성공을 확인하지 못했습니다.**
- `docs/테스트_검증보고서.md`를 읽고 본인 PC에서 재현 기록을 채운 뒤 제출하세요.
- 제출 파일명 `AI 코어프로젝트 2_DARTInsight_지역_반_성명.zip`에서 지역/반/성명은 본인의 정보로 수정해야 합니다.
