import pandas as pd
import pytest
from src.config import Settings
from src.data.repository import DataRepository, validate_dataset, parse_amount, won_display, METRICS


@pytest.fixture(scope='module')
def repo():
    return DataRepository(Settings().raw_dir)


def test_dataset_complete(repo):
    s = Settings()
    summary = validate_dataset(repo, s.raw_dir/'report_sections_100.jsonl')
    assert summary['passed'], summary
    assert summary['unique_company_count'] == 100
    assert summary['section_count'] == 3820
    assert summary['finance_rows'] == 2635


def test_stock_code_zeros_preserved(repo):
    assert all(len(code)==6 and code.isdigit() for code in repo.companies.stock_code)
    assert repo.company('00172228')['stock_code'] == '085310'


def test_meta_one_text(repo):
    txt = repo.meta_text('00172228')
    assert '엔케이' in txt
    assert '085310' in txt
    assert '2025' in txt
    assert 'https://dart.fss.or.kr/' in txt


def test_all_companies_have_financial_rows(repo):
    assert len(repo.finance_by_id) == 100


@pytest.mark.parametrize('original,result', [
    ('2,000',2000), ('(1,234)',-1234), ('-',None), ('',None),
    (None,None), (' 99 ',99), ('abc',None), ('-5',-5)])
def test_safe_amount(original,result):
    assert parse_amount(original) == result


def test_finance_baseline_correct(repo):
    value = repo.metric('00172228','자산총계',2025)
    assert value is not None
    assert value['currency'] == 'KRW'
    assert value['year'] == 2025
    assert value['fs_div'] in ('CFS','OFS')
    assert value['value'] != 0
    assert repo.metric('00172228','자산총계',2024)['year'] == 2024


def test_missing_metric_never_assumed_zero(repo):
    assert repo.metric('00172228', 'not real') is None
    assert repo.metric('00172228', '매출액',1999) is None


def test_company_mismatch_raises(repo):
    with pytest.raises(KeyError):
        repo.company('99999999')
