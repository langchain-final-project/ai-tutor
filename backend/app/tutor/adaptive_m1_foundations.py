"""Finite typed parameter templates, exact proof validation and conservative DB fallback."""
from copy import deepcopy
from functools import lru_cache
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import random
import re

from .adaptive_linear import performance
from .adaptive_m1_proofs import checked_solution, semantic
from .problem_target import prepare_target
from .step_verifier import normalize_math_text

ROOT=Path(__file__).resolve().parents[3]
GRAPH=ROOT/'data/adaptive_learning/m1_s1_foundations_graph.json'
VERSION='m1-s1-foundations-v1'
SUPPORTED=frozenset(['7101001', '7101002', '7101005', '7101008', '7101017', '7101022', '7101038', '7102001', '7102003', '7102012', '7102013', '7102014', '7102015', '7102016', '7102018', '7102020', '7102022', '7102023', '7102025', '7102026', '7102027', '7102029', '7102030', '7102035', '7102036', '7102042', '7103001', '7103016', '7103017', '7103018', '7103022', '7103023', '7103024', '7103025', '7103027', '7103028', '7103029', '7103030', '7103032', '7103033', '7103038', '7103040', '7103044', '7103052', '7103057', '7103058', '7103063', '7103064', '7103079'])
# Unit 2 extensions use the same exact proof gate and DB fallback.
from .m1_unit2 import UNIT2_TYPES
SUPPORTED=SUPPORTED | UNIT2_TYPES.keys()
MAX_TRIES=48
NUMBER=re.compile(r'(?<![A-Za-z0-9])(?:[0-9]+\.[0-9]+|\.[0-9]+|[0-9]+)')
REASONS={
    'maintain':'같은 개념과 문제 조건을 유지한 새 문제에 적용해요.',
    'review_baseline':'처음 문제의 개념·표현·수치 조건으로 기억을 확인해요.',
    'increase_one_parameter':'혼자 해결한 결과에 따라 수치 조건 한 가지의 자릿수를 늘려요.',
    'change_presentation':'같은 목표의 다른 검증된 문제 틀에 적용해요.',
    'maintain_ceiling':'현재 생성 범위의 조건을 유지하며 연습해요.',
}


def clean(text):
    return normalize_math_text(text).strip()


def mutable(text,match):
    # Exponents, 0/1 identities, and numbered task labels are structural constants.
    prefix=text[:match.start()]
    if (re.search(r'\^\s*\(?\s*[+-]?\s*$',prefix)
            or re.search(r'(?:^|\n)\s*\(\s*$',prefix) and text[match.end():].startswith(')')
            or Fraction(match[0]) in (0,1)):
        return False
    return True


def slots(text):
    return list(dict.fromkeys(m[0] for m in NUMBER.finditer(text) if mutable(text,m)))


def skeleton(text):
    text=clean(text)
    return ''.join(NUMBER.sub(lambda m:'#' if mutable(text,m) else m[0],text).split())


def _ids(value):
    if isinstance(value,dict):
        if 'concept_id' in value: yield value['concept_id']
        for child in value.values(): yield from _ids(child)
    elif isinstance(value,list):
        for child in value: yield from _ids(child)


@lru_cache(maxsize=8)
def _load(graph_path,bank_path,stamps):
    graph=json.loads(Path(graph_path).read_text(encoding='utf-8'))
    bank=Path(bank_path)
    ids=set()
    for unit in ('01','02','03'):
        ids.update(_ids(json.loads((bank/f'm1/m1_s1_u{unit}_concepts.json').read_text(encoding='utf-8-sig'))))
    if ids!={c['concept_id'] for c in graph['concepts']}:
        raise ValueError('Concept inventory differs from actual M1-S1 files')
    topics={r['source_topic_code']:r for r in json.loads((bank/'topic_concept_map.json').read_text(encoding='utf-8-sig'))
            if r['grade']==1 and r['semester']==1 and r['unit_code'] in ('01','02','03')}
    if topics.keys()!=graph['types'].keys():
        raise ValueError('Type inventory differs from actual mapping')
    for edge in graph['edges']:
        if edge['from'] not in ids or edge['to'] not in ids:
            raise ValueError('Missing prerequisite concept')
    from collections import defaultdict,deque
    indegree=dict.fromkeys(ids,0);children=defaultdict(list)
    for edge in graph['edges']:
        indegree[edge['to']]+=1;children[edge['from']].append(edge['to'])
    queue=deque(c for c,d in indegree.items() if d==0);visited=0
    while queue:
        current=queue.popleft();visited+=1
        for child in children[current]:
            indegree[child]-=1
            if indegree[child]==0:queue.append(child)
    if visited!=len(ids):
        raise ValueError('Prerequisite graph contains a cycle')
    for code,node in graph['types'].items():
        if set(node['concept_ids'])!=set(topics[code]['concept_ids']):
            raise ValueError('Concept map mismatch')
        node['name']=topics[code]['source_topic_name']
        reachable=set(node['concept_ids'])
        while True:
            expanded=reachable|{e['from'] for e in graph['edges'] if e['to'] in reachable}
            if expanded==reachable: break
            reachable=expanded
        node['reachable_concepts']=sorted(reachable)
        for template in node['template_ids']:
            t=graph['templates'][template]
            if t['type_code']!=code or not set(t['required_concept_ids'])<=reachable:
                raise ValueError('Template prerequisites differ from this type')
    return graph


def load_graph():
    bank=Path(os.getenv('DIDGO_CONCEPT_BANK_DIR',str(ROOT/'data/concept_bank')))
    paths=[GRAPH,bank/'topic_concept_map.json',*(bank/f'm1/m1_s1_u{u}_concepts.json' for u in ('01','02','03'))]
    return _load(str(GRAPH),str(bank),tuple(p.stat().st_mtime_ns for p in paths))


def signature(text):
    from .learning_catalog import problem_key
    return problem_key(text)


def describe(text,code):
    text=clean(text)
    parameters=slots(text)
    if not parameters or len(parameters)>24:
        return None
    widths=[0 if '.' in p and Fraction(p)<1 else len(p.split('.')[0]) for p in parameters]
    if max(widths)>4:
        return None
    prepared=prepare_target(text)
    goal=semantic(prepared)
    goal[0]=code
    conceptual=(goal[2]=='Unit2Problem' and (prepared.problem.kind in {'omit','expand','pair','condition'} or code in {'7103065','7103087'})) or goal[2] in {'SignedQuantity','ExpressionModel','PolynomialParts','DegreeProblem','LikeTermsProblem','LawIdentification'}
    return {'family':code,'template':text,'parameters':parameters,'widths':widths,'semantic':goal,
            'difficulty_rule':'conceptual_hold' if conceptual else 'numeric_parameter'}


def profile(text,code):
    try:
        graph=load_graph()
        if code not in SUPPORTED or not graph['types'][code]['template_ids']:
            return None
        candidate=describe(text,code)
        if candidate is None or not checked_solution(candidate['template'],code):
            return None
        # Expression type is catalog-labelled rather than parsed: accept only reviewed syntax.
        if prepare_target(text).analysis['status']=='linear_expression' and not any(
                skeleton(candidate['template'])==skeleton(graph['templates'][i]['source_text'])
                for i in graph['types'][code]['template_ids']):
            return None
        return candidate
    except (OSError,ValueError,KeyError,TypeError,ArithmeticError):
        return None


def policy(origin,previous,result,mode,review_round):
    chosen=deepcopy(previous or origin)
    if mode=='review' and review_round==1:
        return deepcopy(origin),'review_baseline'
    if result!='independent': return chosen,'maintain'
    if mode=='review' and review_round==3: return chosen,'change_presentation'
    if chosen.get('difficulty_rule')=='conceptual_hold':
        return chosen,'maintain_ceiling'
    indices=list(range(len(chosen['widths'])))
    # Increasing a numerator beyond a one-digit denominator/concentration would
    # violate the original relationship; raise the upper bound instead.
    if chosen.get('family') in {'7103077','7103084','7103085','7103086'}:
        indices.sort(key=lambda i: chosen['parameters'][i]!=str(dict(prepare_target(chosen['template']).problem.values).get('B')))
    for i in indices:
        width=chosen['widths'][i]
        occurrences=sum(m[0]==chosen['parameters'][i] and mutable(chosen['template'],m) for m in NUMBER.finditer(chosen['template']))
        if 0<width<3 and occurrences==1:
            chosen['widths'][i]+=1
            return chosen,'increase_one_parameter'
    return chosen,'maintain_ceiling'


def _instantiate(spec,rng):
    replacements={}
    for literal,width in zip(spec['parameters'],spec['widths']):
        if '.' in literal:
            places=len(literal.split('.')[1])
            whole=0 if width==0 else rng.randint(10**(width-1),10**width-1)
            digits=rng.randint(1,10**places-1)
            value=f'{whole}.{digits:0{places}d}'
        else:
            value=str(rng.randint(max(2,10**(width-1)),10**width-1))
        replacements[literal]=value
    text=spec['template']
    target=NUMBER.sub(lambda m:replacements[m[0]] if mutable(text,m) else m[0],text)
    if spec.get('family') in UNIT2_TYPES:
        from .m1_unit2 import repair_candidate
        target=repair_candidate(target,spec['family'],rng)
    return target


def generate(*,code,origin,previous,result,mode,review_round,seen,seed,focus=()):
    graph=load_graph()
    if code not in SUPPORTED or not graph['types'][code]['template_ids']:
        return None
    node=graph['types'][code]
    chosen,decision=policy(origin,previous,result,mode,review_round)
    if chosen.get('family')!=code or chosen['semantic']!=origin['semantic']:
        return None
    rng=random.Random(seed)
    transfer=decision=='change_presentation'
    if transfer:
        peers=[]
        for ident in node['template_ids']:
            p=describe(graph['templates'][ident]['source_text'],code)
            if (p and p['semantic']==chosen['semantic'] and skeleton(p['template'])!=skeleton(chosen['template'])
                    and max(p['widths'])<=max(chosen['widths'])
                    and abs(len(p['parameters'])-len(chosen['parameters']))<=1):
                peers.append(p)
        if not peers:
            return None  # No approved transfer form: use the existing same-type DB selector.
        chosen=deepcopy(rng.choice(peers))
    used={signature(t) for t in seen}
    for _ in range(MAX_TRIES):
        target=_instantiate(chosen,rng)
        current=describe(target,code)
        if not current or current['semantic']!=chosen['semantic'] or current['widths']!=chosen['widths']:
            continue
        key=signature(target)
        if key is None or key in used:
            continue
        steps=checked_solution(target,code)
        if not steps:
            continue
        ident='generated-m1-foundations:'+hashlib.sha256((VERSION+'|'+code+'|'+repr(key)).encode()).hexdigest()[:24]
        template=next((i for i in node['template_ids'] if skeleton(graph['templates'][i]['source_text'])==skeleton(chosen['template'])),None)
        template_origin='catalog_seed' if template else 'verified_student_source'
        if template is None:
            template='M1-TYPED-'+code+'-'+hashlib.sha256(skeleton(chosen['template']).encode()).hexdigest()[:16]
        required=(graph['templates'][template]['required_concept_ids'] if template in graph['templates'] else node['concept_ids'])
        metadata={'version':VERSION,'template_id':template,'origin_profile':origin,'profile':chosen,
                  'concept_ids':node['concept_ids'],'graph_concepts':node['reachable_concepts'],
                  'required_concept_ids':required,'template_origin':template_origin,
                  'source_template_sha256':hashlib.sha256(chosen['template'].encode()).hexdigest(),
                  'focus_concept_ids':[c for c in focus if c in node['reachable_concepts']],
                  'performance':result,'decision':decision,'reason':REASONS[decision],
                  'review_round':review_round if mode=='review' else None,'transfer':transfer,
                  'expected_answer':steps[-1],'example_solution':steps}
        return {'id':ident,'source_question_id':ident,'type_code':code,'type_name':node['name'],
                'question_text':target,'target_text':target,'unit':(1,1,node['unit_code']),'adaptive':metadata}
    return None
