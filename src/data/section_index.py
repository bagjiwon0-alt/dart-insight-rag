"""FTS5 local document discovery over the user-provided OpenDART report sections.
The original JSONL is immutable and remains the source of truth.
"""
from __future__ import annotations
import json
import re
import sqlite3
from pathlib import Path

SCHEMA = '''
CREATE TABLE IF NOT EXISTS sections (
 section_id TEXT PRIMARY KEY, corp_code TEXT NOT NULL, corp_name TEXT NOT NULL,
 title TEXT NOT NULL, body TEXT NOT NULL, url TEXT NOT NULL,
 rcept_no TEXT NOT NULL, report_date TEXT NOT NULL, business_year TEXT NOT NULL,
 source_type TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sections_corp_idx ON sections(corp_code);
CREATE VIRTUAL TABLE IF NOT EXISTS section_fts USING fts5(
 section_id UNINDEXED, corp_code UNINDEXED, title, body,
 tokenize='unicode61'
);
'''


def connect(db_path: Path):
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    return db


def build_section_index(jsonl_path: Path, db_path: Path) -> int:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as db:
        db.executescript(SCHEMA)
        count = db.execute('SELECT COUNT(*) FROM sections').fetchone()[0]
        if count:
            return count
        with open(jsonl_path, encoding='utf-8') as f:
            for line in f:
                s = json.loads(line)
                db.execute('INSERT OR REPLACE INTO sections VALUES(?,?,?,?,?,?,?,?,?,?)', (
                    s['id'], s['corp_code'], s['corp_name'], s['section_title'],
                    s['text'], s['report_url'], s['rcept_no'], s['report_date'],
                    str(s['business_year']), s['source_type']))
                db.execute('INSERT INTO section_fts(section_id,corp_code,title,body) VALUES(?,?,?,?)',
                           (s['id'], s['corp_code'], s['section_title'], s['text']))
        db.commit()
        return db.execute('SELECT COUNT(*) FROM sections').fetchone()[0]


def _words(query: str):
    # quote individual phrases so user punctuation / FTS syntax cannot inject queries
    tokens = re.findall(r'[가-힣a-zA-Z0-9]{2,}', query)
    seen = []
    for t in tokens:
        if t not in seen and t not in {'2025년', '2024년', '기업', '회사', '관련', '어떤', '알려줘', '있나요'}:
            seen.append(t)
    return seen[:8]


def _as_section(r):
    return {'id': r['section_id'], 'corp_code': r['corp_code'],
            'corp_name': r['corp_name'], 'section_title': r['title'],
            'text': r['body'], 'report_url': r['url'],
            'rcept_no': r['rcept_no'], 'report_date': r['report_date'],
            'business_year': r['business_year'], 'source_type': r['source_type']}


def search_sections(db_path: Path, corp_code: str, queries: list[str], limit: int = 12):
    if not db_path.exists():
        raise FileNotFoundError('섹션 인덱스가 없습니다. python -m scripts.prepare_data를 실행하세요.')
    found, seen = [], set()
    with connect(db_path) as db:
        for q in queries:
            words = _words(q)
            if not words:
                continue
            # OR supports finding something even for longer questions.
            fts = ' OR '.join(f'"{w}"' for w in words)
            try:
                rows = db.execute('''SELECT s.* FROM section_fts f
                  JOIN sections s ON s.section_id = f.section_id
                  WHERE section_fts MATCH ? AND f.corp_code=?
                  ORDER BY bm25(section_fts, 0, 0, 4, 1) LIMIT ?''', (fts, corp_code, limit)).fetchall()
            except sqlite3.OperationalError:
                rows = []
            for r in rows:
                if r['section_id'] not in seen:
                    found.append(_as_section(r))
                    seen.add(r['section_id'])
                if len(found) >= limit:
                    break
            if len(found) >= limit:
                break
        if not found:
            rows = db.execute('''SELECT * FROM sections WHERE corp_code=?
              ORDER BY CASE WHEN title LIKE '%회사의 개요%' THEN 0 ELSE 1 END, section_id LIMIT ?''',
              (corp_code, min(limit, 4))).fetchall()
            found = [_as_section(r) for r in rows]
    return found[:limit]


def get_section(db_path: Path, section_id: str):
    with connect(db_path) as db:
        row = db.execute('SELECT * FROM sections WHERE section_id=?', (section_id,)).fetchone()
        return _as_section(row) if row else None


def find_companies_mentioning(db_path: Path, keyword: str, limit=100) -> list[str]:
    """Literal substring match: avoids FTS missing Korean compound nouns."""
    keyword = keyword.strip()
    if len(keyword) < 2:
        return []
    with connect(db_path) as db:
        rows = db.execute("SELECT DISTINCT corp_code FROM sections "
                          "WHERE instr(body, ?) > 0 ORDER BY corp_code LIMIT ?",
                          (keyword, limit)).fetchall()
        return [r[0] for r in rows]
