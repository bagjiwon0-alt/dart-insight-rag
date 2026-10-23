"""Offline check; no LLM/Chroma dependencies."""
import json
from src.config import Settings
from src.data.repository import DataRepository, validate_dataset


def main():
    s = Settings()
    repo = DataRepository(s.raw_dir)
    result = validate_dataset(repo, s.raw_dir/'report_sections_100.jsonl')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
