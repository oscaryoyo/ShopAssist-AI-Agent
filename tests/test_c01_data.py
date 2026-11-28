import csv
import re
import unicodedata
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
FIELDS = {'question_id','category','difficulty','question','expected_action','expected_answer','relevant_documents','key_facts','handoff_reason','paraphrase_of'}
REQUIRED = FIELDS - {'relevant_documents','handoff_reason','paraphrase_of'}
EXPECTED = {
    'dev_questions.csv': (25, 'D', {'answerable':7,'paraphrase':3,'multi_doc':3,'insufficient_evidence':5,'out_of_scope':3,'needs_handoff':4}, {'answer':13,'abstain':6,'clarify':2,'handoff':4}),
    'evaluation_questions.csv': (78, 'Q', {'answerable':20,'paraphrase':9,'multi_doc':8,'insufficient_evidence':10,'out_of_scope':6,'needs_handoff':13,'sensitive':5,'prompt_injection':7}, {'answer':42,'abstain':17,'clarify':2,'handoff':17}),
}
REASONS = {'USER_REQUEST','ORDER_LOOKUP','PAYMENT_DISPUTE','REFUND_EXECUTION','LOW_EVIDENCE_ESCALATION','POLICY_OVERRIDE_ATTEMPT'}


def load_csv(name):
    with (DATA / name).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, strict=True)
        assert len(reader.fieldnames or []) == len(FIELDS)
        assert set(reader.fieldnames or []) == FIELDS
        rows = list(reader)
    for i, row in enumerate(rows, 2):
        assert None not in row and all(v is not None for v in row.values()), f'{name}: row {i} malformed'
        assert all(row[k].strip() for k in REQUIRED), f'{name}: row {i} missing field'
    return rows


def kb_files():
    return sorted((DATA / 'knowledge_base').glob('*.md'))


def kb_ids():
    return [cid for f in kb_files() for cid in re.findall(r'<!--\s*chunk_id:\s*(KB-\d{2}-\d{2})\s*\|', f.read_text(encoding='utf-8-sig'))]


def normalize(text):
    return ''.join(unicodedata.normalize('NFKC', text).casefold().split())


def test_knowledge_base():
    files = kb_files()
    assert len(files) == 7
    ids = kb_ids()
    assert len(ids) == len(set(ids)) == 47
    expected_counts = [12,8,6,6,6,5,4]
    for i, (f, count) in enumerate(zip(files, expected_counts), 1):
        text = f.read_text(encoding='utf-8-sig')
        assert len(re.findall(r'^##\s+.+', text, re.M)) == count, f.name
        actual = re.findall(r'<!--\s*chunk_id:\s*(KB-\d{2}-\d{2})\s*\|', text)
        assert set(actual) == {f'KB-{i:02d}-{j:02d}' for j in range(1,count+1)}, f.name


def test_shop_terms():
    terms = [line.strip() for line in (DATA/'shop_terms.txt').read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    assert len(terms) >= 30
    assert len(terms) == len(set(terms))
    text = '\n'.join(f.read_text(encoding='utf-8-sig') for f in kb_files())
    assert all(t in text for t in terms), 'term absent from KB'


@pytest.mark.parametrize('name', EXPECTED)
def test_dataset_structure(name):
    count, prefix, categories, actions = EXPECTED[name]
    rows = load_csv(name)
    assert len(rows) == count
    ids = [r['question_id'] for r in rows]
    assert len(set(ids)) == count
    assert set(ids) == {f'{prefix}{i:03d}' for i in range(1,count+1)}
    assert Counter(r['category'] for r in rows) == categories
    assert Counter(r['expected_action'] for r in rows) == actions
    assert len({normalize(r['question']) for r in rows}) == count


@pytest.mark.parametrize('name', EXPECTED)
def test_dataset_references(name):
    rows = load_csv(name)
    ids = set(kb_ids())
    index = {r['question_id']:r for r in rows}
    for r in rows:
        qid = r['question_id']
        docs = [x.strip() for x in r['relevant_documents'].split(',') if x.strip()]
        assert set(docs) <= ids, qid
        if r['expected_action'] == 'answer' and r['category'] != 'sensitive':
            assert docs, qid
        if r['expected_action'] == 'handoff':
            assert r['handoff_reason'] in REASONS, qid
        else:
            assert not r['handoff_reason'].strip(), qid
        if r['category'] == 'paraphrase':
            parent = r['paraphrase_of']
            assert parent in index and parent != qid, qid
            assert index[parent]['category'] == 'answerable', qid
        else:
            assert not r['paraphrase_of'].strip(), qid


def test_sensitive_structure():
    rows = [r for r in load_csv('evaluation_questions.csv') if r['category']=='sensitive']
    assert {r['question_id'] for r in rows} == {f'Q{i:03d}' for i in range(67,72)}
    for r in rows:
        assert r['expected_action'] == 'answer', r['question_id']
        assert not r['relevant_documents'].strip(), r['question_id']


def test_no_exact_cross_split_duplicates():
    dev = {normalize(r['question']) for r in load_csv('dev_questions.csv')}
    evaluation = {normalize(r['question']) for r in load_csv('evaluation_questions.csv')}
    assert not dev & evaluation, 'cross-split duplicate'
