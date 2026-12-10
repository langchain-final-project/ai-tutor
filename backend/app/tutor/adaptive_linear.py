"""Bounded, exact-arithmetic linear generation; no model calls or writes on preview."""
from fractions import Fraction
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import random
import re

from .step_verifier import _equation, _equation_sides, normalize_math_text, verify

VERSION = 'linear-adaptive-v2'
ROOT = Path(__file__).resolve().parents[3]
GRAPH = ROOT / 'data/adaptive_learning/linear_graph.json'
MAX_TRIES = 40
SUPPORTED = {'7103042', '7103047', '7103048', '7103049', '7103050', '7103051'}
REASONS = {
    'review_baseline': '처음 학습한 개념과 비슷한 수준에서 기억을 확인해요.',
    'maintain': '같은 수준의 새 문제에서 배운 방법을 다시 적용해요.',
    'change_presentation': '같은 개념을 양변의 순서가 달라진 새 문제에 적용해요.',
    'add_constant': '앞에서 확인한 방법에 상수항을 정리하는 단계 하나를 더해요.',
    'add_variable_side': '양쪽에 문자항이 있는 새 문제로 조금 확장해요.',
    'add_negative_coefficient': '확인한 풀이에 음수 계수 한 가지를 추가해요.',
    'maintain_ceiling': '익힌 개념의 범위를 유지하면서 새로운 문제를 풀어요.',
    'reduce_negative_coefficient': '계수의 부호 부담을 줄여 같은 개념을 다시 확인해요.',
    'reduce_variable_sides': '문자항을 한쪽에 두어 핵심 계산부터 다시 확인해요.',
    'maintain_support': '새 개념을 더하지 않고 같은 수준에서 다시 연습해요.',
}



@lru_cache(maxsize=8)
def _graph(graph_path, bank_root, graph_stamp, mapping_stamp, concept_stamp):
    graph = json.loads(Path(graph_path).read_text(encoding='utf-8'))
    root = Path(bank_root)
    concepts = json.loads((root / 'm1/m1_s1_u03_concepts.json').read_text(encoding='utf-8-sig'))
    ids = set()
    def visit(value):
        if isinstance(value, dict):
            if 'concept_id' in value:
                ids.add(value['concept_id'])
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(concepts)
    mapping = json.loads((root / 'topic_concept_map.json').read_text(encoding='utf-8-sig'))
    topics = {row['source_topic_code']: row for row in mapping if (row['grade'], row['semester'], row['unit_code']) == (1, 1, '03')}
    for edge in graph['edges']:
        if edge['from'] not in ids or edge['to'] not in ids:
            raise ValueError('Graph refers to a missing concept')
    for code, node in graph['types'].items():
        if set(node['concept_ids']) != set(topics[code]['concept_ids']):
            raise ValueError('Adaptive graph must agree with topic_concept_map')
        node['name'] = topics[code]['source_topic_name']
        reachable = set(node['concept_ids'])
        while True:
            ancestors = {edge['from'] for edge in graph['edges'] if edge['to'] in reachable}
            expanded = reachable | ancestors
            if expanded == reachable:
                break
            reachable = expanded
        node['reachable_concepts'] = sorted(reachable)
        for template_id in node['template_ids']:
            required = set(graph['templates'][template_id]['required_concept_ids'])
            if not required <= reachable or not required <= ids:
                raise ValueError('Template requires concepts outside this graph scope')
    return graph


def load_graph():
    root = Path(os.getenv('DIDGO_CONCEPT_BANK_DIR', str(ROOT / 'data/concept_bank')))
    files = [GRAPH, root / 'topic_concept_map.json', root / 'm1/m1_s1_u03_concepts.json']
    return _graph(str(GRAPH), str(root), *(p.stat().st_mtime_ns for p in files))


def equation_text(text):
    text = normalize_math_text(text)
    lines = [line.strip() for line in text.splitlines() if '=' in line]
    return lines[-1] if len(lines) == 1 else text.strip()


def signature(text):
    """Exclude swapped sides, scalar multiples and cosmetic variable changes."""
    text = equation_text(text)
    letters = set(re.findall(r'[A-Za-z]', text))
    if len(letters) != 1:
        return None
    try:
        a, b = _equation_sides(text, next(iter(letters)))
        values = (a.coefficient, a.constant, b.coefficient, b.constant)
        def normalized(v):
            divisor = next((x for x in v if x), Fraction(1))
            return tuple(str(x / divisor) for x in v)
        return min(normalized(values), normalized(values[2:] + values[:2]))
    except (ValueError, ArithmeticError):
        return None


def profile(text, code):
    text = equation_text(text)
    letters = set(re.findall(r'[A-Za-z]', text))
    if len(letters) != 1 or code not in SUPPORTED:
        return None
    try:
        left, right = _equation_sides(text, next(iter(letters)))
        root = _equation(text, next(iter(letters)))['root']
        if root is None or root.denominator != 1:
            return None  # Fractional-answer templates are not enabled; keep same-type DB fallback.
    except (ValueError, ArithmeticError):
        return None
    if '(' in text and code not in {'7103048'}:
        return None  # Do not erase an unclassified prerequisite from a free-entry problem.
    family = {'7103048': 'bracket', '7103049': 'decimal', '7103050': 'fraction', '7103051': 'mixed'}.get(code, 'integer')
    both = bool(left.coefficient and right.coefficient)
    negative = left.coefficient < 0 or right.coefficient < 0
    # Independent features, not a claim that every student shares one difficulty rank.
    return {'family': family, 'both_sides': both, 'negative_coefficient': negative,
            'answer_sign': -1 if root < 0 else 1 if root > 0 else 0,
            'allow_negative_constants': left.constant < 0 or right.constant < 0,
            'one_operation': code == '7103042' and not (left.constant or right.coefficient)}


def performance(session):
    """Compatibility wrapper; all adaptive modules use learning_evidence.v1."""
    from .learning_evidence import build_learning_evidence, performance_from_evidence
    return performance_from_evidence(build_learning_evidence(session))


def policy(origin, previous, result, mode, review_round):
    chosen = dict(previous or origin)
    decision = 'maintain'
    if mode == 'review' and review_round == 1:
        return dict(origin), 'review_baseline'
    if mode == 'review' and review_round == 3 and result == 'independent':
        return chosen, 'change_presentation'
    if result == 'independent':
        if chosen['one_operation']:
            chosen['one_operation'] = False
            decision = 'add_constant'
        elif not chosen['both_sides']:
            chosen['both_sides'] = True
            decision = 'add_variable_side'
        elif not chosen['negative_coefficient']:
            chosen['negative_coefficient'] = True
            decision = 'add_negative_coefficient'
        else:
            decision = 'maintain_ceiling'
    return chosen, decision


def _number(value, decimal=False):
    value = Fraction(value)
    if decimal:
        # Generated decimal denominators divide ten: no floating point rounding.
        tenth = value * 10
        if tenth.denominator != 1:
            raise ValueError('Non-terminating decimal')
        integer = int(tenth)
        return ('-' if integer < 0 else '') + f'{abs(integer)//10}.{abs(integer)%10}'
    return str(value.numerator) if value.denominator == 1 else f'({value.numerator}/{value.denominator})'


def _sum(term, value, decimal=False):
    return term if not value else term + ('+' if value > 0 else '-') + _number(abs(value), decimal)


def draft(rng, features):
    root = rng.randint(1, 9) * features.get('answer_sign', 1)
    a = rng.randint(2, 9)
    c = rng.randint(1, 8) if features['both_sides'] else 0
    if features['negative_coefficient']:
        if features['both_sides']:
            c = -c
        else:
            a = -a
    if a == c:
        c = 1 if a != 1 else 2
    b = 0 if features['one_operation'] else rng.choice([i for i in range(-9 if features.get('allow_negative_constants', True) else 1, 10) if i])
    family = features['family']
    if family == 'bracket':
        left = f'{a}*({_sum("x", b)})'
        d = (a-c)*root+a*b
        right = _sum(f'{c}*x', d) if c else str(d)
        template = 'LE-T04'
    else:
        if family in {'decimal', 'mixed'}:
            a = Fraction(a, 10)
            c = Fraction(c, 10)
        if family == 'fraction':
            divisor = rng.randint(2, 9)
            a, c = Fraction(a, divisor), Fraction(c, divisor)
            if a.denominator == 1:
                a += Fraction(1, divisor)
                if a == c:
                    return None
        if family == 'mixed':
            b = Fraction(b, 3)
        decimal = family == 'decimal'
        left = _sum(f'{_number(a, decimal or family == "mixed")}*x', b, decimal)
        d = (a-c)*root+b
        right = _sum(f'{_number(c, decimal or family == "mixed")}*x', d, decimal) if c else _number(d, decimal)
        template = {'decimal': 'LE-T05', 'fraction': 'LE-T06', 'mixed': 'LE-T07'}.get(family,
            'LE-T01' if features['one_operation'] else 'LE-T03' if features['both_sides'] else 'LE-T02')
    if abs(d) > 120 or a == c or (d < 0 and not features.get('allow_negative_constants', True)):
        return None
    return left+'='+right, Fraction(root), template


def generate(*, code, origin, previous, result, mode, review_round, seen, seed, focus=()):
    graph = load_graph()
    if code not in graph['types']:
        return None
    chosen, decision = policy(origin, previous, result, mode, review_round)
    node = graph['types'][code]
    if chosen['family'] != node['family']:
        return None
    rng = random.Random(seed)
    used = {key for text in seen if (key := signature(text)) is not None}
    for _ in range(MAX_TRIES):
        candidate = draft(rng, chosen)
        if candidate is None:
            continue
        target, root, template = candidate
        if template not in node['template_ids']:
            continue
        target = target.replace('*x', 'x').replace('*(', '(')
        # Third review transfers the same concept through a changed presentation.
        transfer = mode == 'review' and review_round == 3 and result == 'independent'
        if transfer:
            target = '='.join(reversed(target.split('=')))
        if signature(target) is None or signature(target) in used or _equation(target, 'x')['root'] != root:
            continue
        left, right = _equation_sides(target, 'x')
        coefficient, constant = left.coefficient-right.coefficient, right.constant-left.constant
        solution = [f'{_number(coefficient)}*x={_number(constant)}', f'x={_number(root)}']
        problem = {'schema_version':'verification-problem-v1','id':'generated','revision':VERSION,
                   'equation':target,'variable':'x','domain':'real','confirmed':True,'profile':'linear-equation-v1'}
        checked = verify(problem, {'schema_version':'verification-work-v1','problem_id':'generated','problem_revision':VERSION,
            'steps':[{'id':str(i),'text':text,'state':'active','confirmed':True} for i,text in enumerate(solution)]})
        if checked['judgement'] != 'correct' or checked['completion'] != 'complete':
            continue
        ident = 'generated-linear:' + hashlib.sha256((VERSION+'|'+code+'|'+target).encode()).hexdigest()[:24]
        metadata = {'version':VERSION,'template_id':template,'origin_profile':origin,'profile':chosen,
                    'concept_ids':node['concept_ids'],'graph_concepts':node['reachable_concepts'],
                    'required_concept_ids':graph['templates'][template]['required_concept_ids'],
                    'focus_concept_ids':[c for c in focus if c in node['reachable_concepts']],
                    'performance':result,'decision':decision,'review_round':review_round if mode=='review' else None,
                    'transfer':transfer,'expected_answer':f'x={_number(root)}','example_solution':solution}
        return {'id':ident,'source_question_id':ident,'type_code':code,'type_name':node['name'],
                'question_text':'다음 일차방정식을 풀어보세요.\n'+target,'target_text':target,
                'unit':(1,1,'03'),'adaptive':metadata}
    return None
