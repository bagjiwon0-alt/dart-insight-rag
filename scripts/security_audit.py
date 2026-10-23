"""Simple package hygiene check. Does not output any found token content."""
import pathlib
import re

ROOT=pathlib.Path(__file__).resolve().parents[1]
SUFFIXES={'.py','.md','.txt','.json','.toml','.yaml','.yml','.example'}


def audit():
    problems=[]
    # Local development needs .env; release packaging excludes it unconditionally.
    # Scan distributable source files only.
    for file in [ROOT/'app.py',ROOT/'requirements.txt',ROOT/'.env.example',
                 *list((ROOT/'src').rglob('*.py')),*list((ROOT/'scripts').rglob('*.py')),
                 *list((ROOT/'docs').rglob('*.md'))]:
        if not file.exists(): continue
        text=file.read_text(encoding='utf-8')
        if re.search(r'(?m)^[ \t]*(?:DART_API_KEY|GMS_KEY|GMS_API_KEY|OPENAI_API_KEY)[ \t]*=[ \t]*[^\s#]+', text):
            problems.append(f'환경변수에 비밀값 포함 가능성: {file.relative_to(ROOT)}')
    return problems


if __name__=='__main__':
    found=audit()
    print('Security audit:', 'PASS' if not found else 'FAIL')
    for issue in found:
        print('-',issue)
    if found: raise SystemExit(1)
