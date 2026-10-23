# OpenDART 2025 사업보고서 데이터 수집기

공식 제출 요구사항 **「데이터 수집 및 색인 스크립트 포함」**에 대응하는 소스코드입니다. 기존 프로젝트가 사용하는 OpenDART의 **2025.12 결산 사업보고서 100개 기업 자료**를 수집·정제·재현할 수 있는 프로그램이며, 새로 API를 호출하지 않고 기존 100개 원본을 복원하는 기능도 포함합니다.

## 모듈 및 제공 자료

- `bulk_collect.py`: 2025 사업보고서 목록 조회, 공시 원문 ZIP(`document.xml`), 기업개황(`company.json`), 재무(`fnlttSinglAcnt.json`) 수집, 단계별 체크포인트, 결과 병합
- `dart_utils.py`: API 호출, XML 본문 섹션 파싱, CSV 저장, 데이터 형식 및 원문 출처 보존
- `bootstrap_existing.py`: 제공된 `data/raw`의 100개 기업을 오프라인 체크포인트로 복원 (새 API 요청 없음)
- `export_snapshot.py`: 완료된 수집 산출물을 RAG 입력 규격 100개 기업 데이터셋으로 내보내고 정합성 검사
- `seed/`: 과거 수집된 10개 기업 원문·개황·재무 샘플과 최초 사업보고서 연결목록
- `data/listed_companies_all.csv`: OpenDART 상장 후보 목록, 보고서 후보를 좁히기 위한 기준 파일

처음 수집할 때만 **DART_API_KEY**를 입력합니다. LLM 질의응답에 사용하는 **GMS_KEY**와 서로 다른 키입니다. 모든 코드는 프로젝트 루트의 `.env`로 키를 읽으며, 제출 ZIP에는 `.env`를 넣지 않습니다.

## Git Bash 실행 (프로젝트 루트에서)

먼저 `python -m pip install -r requirements.txt`를 실행하고 `.env.example`을 복사한 `.env`에서 다음처럼 설정합니다.

```dotenv
DART_API_KEY=여기에_실제_OpenDART_발급키
GMS_KEY=여기에_실제_SSAFY_GMS_키
```

키 값은 예시 자리표시자이며, 실제 키를 코드/README/제출 ZIP에 넣지 않습니다.

### A. 이미 제공된 100개 기업 자료로 검증 (API 키 불필요)

```bash
python -m scripts.collection.bootstrap_existing
python -m scripts.collection.bulk_collect --target 100 --status
python -m scripts.collection.export_snapshot
python -m scripts.check_data
```

`bootstrap_existing`은 **이전 실제 수집 결과를 복원**합니다. 실시간으로 OpenDART에 접속하여 100개를 새로 수집했다는 뜻이 아닙니다.

출력 위치: `scripts/collection/outputs/`, `scripts/collection/checkpoints/`, `data/exports/snapshot_100/` (모두 제출 패키지에서 제외됨). `bootstrap_existing`을 다시 실행할 때 기존 체크포인트를 고치고 싶다면 `--overwrite`를 추가합니다.

### B. 실제 OpenDART API로 신규 기업 추가 수집 (키 및 네트워크 필요)

```bash
python -m scripts.collection.bulk_collect --target 150 --list-only
python -m scripts.collection.bulk_collect --target 150 --max-new 10
python -m scripts.collection.bulk_collect --target 150 --status
```

원본 100개 기업을 우선 유지하고, 추가 사업보고서를 조회합니다. 수집 목표·범위가 2025.12 결산 사업보고서이고 2026년 3월~4월 공시를 검색하므로 다른 사업연도의 현재 공시 목록을 자동 수집하는 프로그램은 아닙니다. `--max-new`는 새 처리 기업 수 상한이므로 사용량과 API 한도를 통제할 수 있습니다. 실패 건만 재수집할 수 있도록 단계별 JSON 체크포인트를 저장합니다. 일일 호출 제한이나 서버 오류가 나면 반복 호출하지 말고 원인을 확인해야 합니다.

### C. 100개 기업 수집 결과를 RAG 입력으로 변환

`--target 100`을 사용하고 **100개 기업 모두 완료**한 데이터에 한합니다.

```bash
python -m scripts.collection.export_snapshot --output-dir data/exports/new_snapshot
```

검증된 새 결과를 **현재 서비스 데이터로 교체할 의사가 있을 때만** 다음을 실행합니다.

```bash
python -m scripts.collection.export_snapshot --replace
python -m scripts.prepare_data
python -m scripts.build_index
```

`--replace`는 기존 `data/raw`를 교체하고 이전의 Chroma·FTS·검색 캐시를 지웁니다. 기존 데이터의 백업은 사용자가 먼저 보관하세요. **100개가 아닌 150개를 수집했다고 해서 이를 단순히 앞에서 100개 잘라 현재 서비스를 무단 갱신하지 않습니다.** 별도로 100개 완전 수집 기준으로 데이터 준비를 완료했는지 확인해야 합니다.

## 수집 대상 원본과 품질 유의 사항

- DART `corp_code`와 `rcept_no`로 기업·사업보고서 원문·재무정보를 연결합니다.
- 종목코드 `stock_code`는 문자열로 저장합니다.
- 사업보고서 JSONL은 **본문 섹션**이며 최종 임베딩 청크가 아닙니다. `scripts.prepare_data`/`scripts.build_index` 및 앱 질의 시 청킹·색인이 별도로 이루어집니다.
- 재무 `fs_div` (CFS/OFS), `sj_div`, 당기/전기·전전기, 금액 단위 등을 변경하지 않습니다.
- 자료의 공식 출처: https://opendart.fss.or.kr/ · 이용 조건을 확인하고 외부 공개·재배포 범위를 결정하세요.
- `seed/`와 현재 `data/raw/`은 수집 시점의 스냅샷이므로 두 목록에 소수 기업 차이가 있을 수 있습니다. 새로운 수집은 검증된 현재 `data/raw` 기업을 우선합니다.
- 본 환경에서 API 키를 사용한 실시간 수집을 테스트하지 않았으며, 제공된 스냅샷의 복원·검증·변환을 오프라인으로 검사했습니다.
