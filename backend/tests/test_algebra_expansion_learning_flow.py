"""검수한 새 유형, 별도 작성 문항, 보충 후 원래 학습 목표로 돌아오는 흐름을 확인한다."""

import json
from collections import defaultdict
from datetime import timedelta
from math import lcm

from app.db.student_store import bank_connection
from app.tutor import learning_catalog as catalog
from app.tutor.geometry_exact import spelling
from app.tutor.number_theory import _prime_product
from app.tutor.problem_target import prepare_target
from test_learning_paths import learner as _learner_fixture
from test_learning_paths import login, new_tutor, next_activity, read, start, turn

learner = _learner_fixture

NEW_TYPES = {
    '7101001', '7101002', '7101005', '7101010', '7101016', '8101011',
    '8102001', '8102002', '8102003', '8102020', '8102027', '8102030', '8102035', '8102036',
    '9101039', '9101053', '9102028', '9102029', '9102032', '9102035', '9103005', '9103014', '9103017',
    '7101020', '9103019',
}
REINFORCED = {'7102030', '7102042', '7103063', '8105024', '8105044', '8105077'}
FOLLOWUP_REINFORCED = {'8102027', '8102035', '9101002', '9103014'}


def test_expansion_has_distinct_originals_and_routes_for_all_new_types():
    items, error = catalog.load_catalog()
    assert error is None
    by_type = defaultdict(list)
    for item in items:
        by_type[item['type_code']].append(item)
    with bank_connection(catalog.DEFAULT_BANK) as connection:
        for code in NEW_TYPES | FOLLOWUP_REINFORCED:
            candidates = by_type[code]
            count = 6 if code in FOLLOWUP_REINFORCED else 5
            assert len(candidates) == len({item['source_id'] for item in candidates}) == count, code
            keys = {catalog.problem_key(item['target_text']) for item in candidates}
            assert len(keys) == count and None not in keys, code
            for item in candidates:
                if item.get('source_kind') != 'authored':
                    row = connection.execute('SELECT source_id, source_topic_code FROM questions WHERE id=?',
                                             (item['source_question_id'],)).fetchone()
                    assert tuple(row) == (item['source_id'], code)
                assert prepare_target(item['target_text']).learning_type_code == code
                assert 'answer' not in item and 'expected_answer' not in item
    original_authored_ids = {entry['id'] for entry in json.loads(catalog.AUTHORED_DATA.read_text(encoding='utf-8'))}
    for code in REINFORCED:
        originals = {item['source_id'] for item in by_type[code]
                     if item.get('source_kind') != 'authored' or item['source_id'] in original_authored_ids}
        assert len(originals) == 5, code
        assert len({catalog.problem_key(item['target_text']) for item in by_type[code]}) >= 5
    previous_authored_types = {'7102030', '7102042', '7103063', '7101020', '9103019'}
    authored = [item for item in items if item.get('source_kind') == 'authored' and item['type_code'] in previous_authored_types]
    assert len(authored) == 10
    assert all(item['source_question_id'].startswith('didgo-authored-') for item in authored)


def test_authored_questions_are_rechecked_and_do_not_duplicate_a_used_expression():
    def entry(index, text, answer):
        return {'id': f'didgo-authored-7102030-{index:02}', 'type_code': '7102030',
                'target_text': text, 'expected_answer': answer}

    entries = [
        entry(1, '11/12-3/8+0.25-5/6', '-1/24'),
        entry(2, '0.25-3/8+11/12-5/6', '-1/24'),
        entry(3, '0.5-0.25+2-1', '2'),
    ]
    authored = list(catalog._authored_items(
        (('learning_authored.json', i, row) for i, row in enumerate(entries, 1)), [],
    ))
    assert [item['source_question_id'] for item in authored] == [entries[0]['id']]


def test_extracted_exponent_choice_matches_the_marked_bank_option():
    manifest = catalog.CURATED_DATA.with_name('learning_curated_algebra.json')
    entry = next(entry for entry in json.loads(manifest.read_text()) if 'source_choice' in entry)
    with bank_connection(catalog.DEFAULT_BANK) as connection:
        row = connection.execute('SELECT * FROM questions WHERE id=?', (entry['question_id'],)).fetchone()
        assert catalog._curated_target(row, entry) == entry['target_text']
        assert catalog._curated_target(row, dict(entry, source_choice=entry['source_choice'] + 1)) is None


def _submit(client, session, *lines):
    checked, _ = turn(client, session['id'], lines=lines)
    return checked['state'], checked['events'][-1]['response']


def _open_activity(client, path, code):
    path = next_activity(client, read(client, path))
    attempt = client.get(f"/tutor-sessions/{path['active_session_id']}").json()
    assert prepare_target(attempt['target_text']).learning_type_code == code
    assert path['history'][-1]['is_new_question']
    return path, attempt


def test_repeated_missing_root_leads_to_basic_roots_and_returns_for_review(learner):
    _, _, client, _, clock = learner
    first_text = '다음 이차방정식을 제곱근을 이용하여 풀어라. 2(x-4)^2=18'
    other_text = '다음 이차방정식을 제곱근을 이용하여 풀어라. 3(x+2)^2=15'

    def record(text, square, final):
        source = new_tutor(client, text)
        state, response = _submit(client, source, square, final)
        assert not state['solved']
        assert response['verification']['first_error_step_id'] == 'line-2'
        assert response['evidence']['reason_code'] == 'quadratic_method_missing_root'
        return source

    def availability(session):
        return client.get(f"/tutor-sessions/{session['id']}/learning-availability").json()

    draft = new_tutor(client, first_text)
    assert draft['target_selection']['supports_final_answer']
    state, response = _submit(client, draft, '(x-4)^2=9', 'x=7')
    assert not state['solved'] and response['verification']['first_error_step_id'] is None

    record(first_text, '(x-4)^2=9', '답: x=7')
    duplicate = record(first_text, '(x-4)^2=9', '답: x=7')
    assert 'remediation_suggestion' not in availability(duplicate)

    source = record(other_text, '(x+2)^2=5', '답: x=-2+√5')
    assert 'remediation_suggestion' in availability(source)
    assert _submit(client, source, '(x+2)^2=5', 'x=-2±√5')[0]['solved']
    path = start(client, source)
    path, practice = _open_activity(client, path, '9101002')
    assert _submit(client, practice, 'x²=81/64', 'x=±9/8')[0]['solved']
    path, independent = _open_activity(client, path, '9103014')
    assert not _submit(client, independent, 'x=5±√7')[0]['solved']
    assert _submit(client, independent, '(x-5)^2=7', 'x=5±√7')[0]['independent_verified']

    path = read(client, path)
    assert path['status'] == 'review_scheduled'
    assert client.post('/auth/logout').status_code == 204
    login(client, register=False)
    assert read(client, path)['review_due_at'] == path['review_due_at']
    clock['now'] += timedelta(days=1)
    path, review = _open_activity(client, path, '9103014')
    assert catalog.problem_key(review['target_text']) != catalog.problem_key(independent['target_text'])
    assert _submit(client, review, '(2x-1)^2=5', 'x=(1±√5)/2')[0]['independent_verified']
    assert read(client, path)['history'][-1]['outcome']['code'] == 'review_pass'


def test_repeated_subtraction_distribution_starts_with_multiplying_each_term(learner):
    _, _, client, _, clock = learner
    prompts_and_wrong = (
        ('다항식의 덧셈과 뺄셈으로 계산하여라. (4x+3y+7)-(2x-5y+9)', '2x-2y-2'),
        ('다항식의 덧셈과 뺄셈으로 계산하여라. (7a-4b+5)-(3a+2b-6)', '4a-2b+11'),
    )
    for prompt, wrong in prompts_and_wrong:
        source = new_tutor(client, prompt)
        state, response = _submit(client, source, wrong)
        assert not state['solved']
        assert response['evidence']['reason_code'] == 'algebra_distribution_error'
    assert _submit(client, source, '(7a-4b+5)-(3a+2b-6)=4a-6b+11')[0]['solved']
    path, practice = _open_activity(client, start(client, source), '8102035')
    assert path['phase'] == 'practice'
    assert _submit(client, practice, '2ab(a^2-ab-1)=2a^3b-2a^2b^2-2ab')[0]['solved']
    path, independent = _open_activity(client, path, '8102027')
    given = '(4x+3y+7)+(2x-5y-9)'
    assert not _submit(client, independent, given, '6x-2y-2')[0]['independent_verified']
    assert _submit(client, independent, given, '6x+3y-5y+7-9', '6x-2y-2')[0]['independent_verified']
    assert read(client, path)['status'] == 'review_scheduled'
    clock['now'] += timedelta(days=1)
    path, review = _open_activity(client, path, '8102027')
    assert _submit(client, review, '(4x-2y)+(2x+y+3)=6x-y+3')[0]['independent_verified']
    assert read(client, path)['history'][-1]['outcome']['code'] == 'review_pass'


def test_lcm_from_free_entry_to_independent_and_review(learner):
    _, _, client, _, clock = learner
    source = new_tutor(client, '14와 30의 최소공배수를 구하시오.')
    state, response = _submit(client, source, '최소공배수=420')
    assert not state['solved'] and response['evidence']['reason_code'] == 'lcm_not_least'
    assert _submit(client, source, '14=2*7', '30=2*3*5', '최소공배수=210')[0]['solved']
    path = start(client, source)
    assert path['remediation']['concept_cards']
    question_ids = set()
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert read(client, path)['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
        path, attempt = _open_activity(client, path, '7101020')
        assert path['phase'] == phase
        question_ids.add(path['history'][-1]['source_question_id'])
        values = prepare_target(attempt['target_text']).problem.values
        answer = f'최소공배수={lcm(*values)}'
        if phase == 'independent':
            assert not _submit(client, attempt, answer)[0]['independent_verified']
        state, _ = _submit(client, attempt, *(f'{n}={_prime_product(n)}' for n in values), answer)
        assert state['solved'] and state['independent_verified'] is (phase != 'practice')
    assert len(question_ids) == 3
    assert read(client, path)['history'][-1]['outcome']['code'] == 'review_pass'


def test_quadratic_formula_from_free_entry_to_independent_and_review(learner):
    _, _, client, _, clock = learner
    source = new_tutor(client, '근의 공식을 이용하여 이차방정식을 풀어라. $3x^2-4x-2=0$')
    state, response = _submit(client, source, 'D=(-4)^2-4*3*(-2)=16')
    assert not state['solved'] and response['evidence']['reason_code'] == 'quadratic_method_wrong_discriminant'
    assert _submit(client, source, 'D=(-4)^2-4*3*(-2)=40', '답: x=(4±√40)/6')[0]['solved']
    path = start(client, source)
    assert path['remediation']['concept_cards']
    question_ids = set()
    for phase in ('practice', 'independent', 'review'):
        if phase == 'review':
            assert read(client, path)['status'] == 'review_scheduled'
            clock['now'] += timedelta(days=1)
        path, attempt = _open_activity(client, path, '9103019')
        assert path['phase'] == phase and attempt['target_selection']['supports_final_answer']
        question_ids.add(path['history'][-1]['source_question_id'])
        problem = prepare_target(attempt['target_text']).problem
        c, b, a = problem.original.coefficients
        standard = f'{a}*x^2+({b})*x+({c})=0'
        discriminant = f'D=({b})^2-4*({a})*({c})={b*b-4*a*c}'
        answer = '답: ' + ', '.join(f'x={spelling(dict(root))}' for root in sorted(problem.roots))
        if phase == 'independent':
            assert not _submit(client, attempt, answer)[0]['independent_verified']
        state, _ = _submit(client, attempt, standard, discriminant, answer)
        assert state['solved'] and state['independent_verified'] is (phase != 'practice')
    assert len(question_ids) == 3
    assert read(client, path)['history'][-1]['outcome']['code'] == 'review_pass'
