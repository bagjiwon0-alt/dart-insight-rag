"""python -m scripts.prepare_data -- validates and builds local FTS catalog."""
import json
from src.config import Settings
from src.data.repository import DataRepository, validate_dataset
from src.data.section_index import build_section_index


def main():
    s = Settings()
    repo = DataRepository(s.raw_dir)
    report = validate_dataset(repo, s.raw_dir / 'report_sections_100.jsonl')
    if not report['passed']:
        raise SystemExit('데이터 검증 실패: '+str(report['errors']))
    count = build_section_index(s.raw_dir / 'report_sections_100.jsonl', s.sql_path)
    print(json.dumps({**report, 'fts_indexed': count}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
