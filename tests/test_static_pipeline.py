"""Inspects implementation AST when third-party packages are unavailable."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def test_graph_nodes_present():
    text=(ROOT/'src/rag/graph.py').read_text(encoding='utf-8')
    assert "add_node('retrieve'" in text
    assert "add_node('generate'" in text
    assert 'graph.compile()' in text


def test_three_distinct_prompts():
    from src.prompts.templates import SEARCH_SYSTEM, SELECT_SYSTEM, ANSWER_SYSTEM
    assert all(len(x) > 80 for x in (SEARCH_SYSTEM,SELECT_SYSTEM,ANSWER_SYSTEM))
    assert len(set((SEARCH_SYSTEM,SELECT_SYSTEM,ANSWER_SYSTEM))) == 3


def test_required_project_modules_have_valid_syntax():
    for path in list((ROOT/'src').rglob('*.py'))+list((ROOT/'scripts').glob('*.py'))+[ROOT/'app.py']:
        ast.parse(path.read_text(encoding='utf-8'),filename=str(path))


def test_env_example_has_no_key():
    sample=(ROOT/'.env.example').read_text()
    assert 'GMS_KEY=\n' in sample and 'DART_API_KEY=\n' in sample
    assert not any(line.startswith('OPENAI_API_KEY=') for line in sample.splitlines())
