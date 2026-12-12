"""Bounded unit-1 number templates sharing the existing assessment/review flow."""
from functools import lru_cache
import hashlib
import json
from math import gcd, lcm, prod
import os
from pathlib import Path
import random

from .adaptive_linear import performance
from .number_theory import (PRIME_FACTORIZATION, GREATEST_COMMON_DIVISOR,
    MAX_VALUE, _prime_powers, _prime_product, read_number_theory)
from .number_properties import (DIVISORS, DIVISOR_COUNT, COMMON_DIVISORS, LEAST_COMMON_MULTIPLE,
    _divisors, read_number_property)
from .step_verifier import NUMBER_THEORY_PROFILE, STRUCTURED_REASONING_PROFILE, verify

ROOT = Path(__file__).resolve().parents[3]
GRAPH = ROOT / 'data/adaptive_learning/number_theory_graph.json'
VERSION = 'number-theory-adaptive-v2'
SUPPORTED = {PRIME_FACTORIZATION, GREATEST_COMMON_DIVISOR, DIVISORS, DIVISOR_COUNT, COMMON_DIVISORS, LEAST_COMMON_MULTIPLE}
MAX_TRIES = 80
PRIMES = (2,3,5,7,11,13,17,19,23,29,31)
REASONS = {
    'review_baseline':'처음 문제와 비슷한 소인수 구성으로 기억을 확인해요.',
    'maintain':'같은 조건 수준의 새 문제에서 배운 방법을 다시 적용해요.',
    'add_factor':'소인수의 반복 횟수를 한 단계 늘려 적용해요.',
    'add_prime_kind':'서로 다른 소인수 한 종류를 추가해 적용해요.',
    'change_presentation':'같은 개념을 수의 제시 순서나 표현이 달라진 문제에 적용해요.',
    'maintain_ceiling':'현재 범위를 유지하며 새로운 수로 연습해요.',
}


def _ids(value):
    if isinstance(value,dict):
        if 'concept_id' in value:
            yield value['concept_id']
        for child in value.values():
            yield from _ids(child)
    elif isinstance(value,list):
        for child in value:
            yield from _ids(child)


@lru_cache(maxsize=8)
def _load(graph_path, bank_path, stamps):
    graph=json.loads(Path(graph_path).read_text(encoding='utf-8'))
    bank=Path(bank_path)
    ids=set(_ids(json.loads((bank/'m1/m1_s1_u01_concepts.json').read_text(encoding='utf-8-sig'))))
    if {c['concept_id'] for c in graph['concepts']} != ids:
        raise ValueError('Graph concept inventory differs from the actual unit')
    topics={r['source_topic_code']:r for r in json.loads((bank/'topic_concept_map.json').read_text(encoding='utf-8-sig'))
            if (r['grade'],r['semester'],r['unit_code'])==(1,1,'01')}
    if graph['types'].keys() != topics.keys():
        raise ValueError('Graph type inventory differs from the actual map')
    for edge in graph['edges']:
        if edge['from'] not in ids or edge['to'] not in ids or edge['kind'] != 'prerequisite':
            raise ValueError('Invalid concept edge')
    for code,node in graph['types'].items():
        if set(node['concept_ids']) != set(topics[code]['concept_ids']) or not set(node['concept_ids']) <= ids:
            raise ValueError('Concept references differ from the actual map')
        node['name']=topics[code]['source_topic_name']
        reachable=set(node['concept_ids'])
        while True:
            expanded=reachable | {e['from'] for e in graph['edges'] if e['to'] in reachable}
            if expanded==reachable:
                break
            reachable=expanded
        node['reachable_concepts']=sorted(reachable)
        for template in node['template_ids']:
            if not set(graph['templates'][template]['required_concept_ids']) <= reachable:
                raise ValueError('Template prerequisites are outside the concept graph')
    return graph


def load_graph():
    bank=Path(os.getenv('DIDGO_CONCEPT_BANK_DIR',str(ROOT/'data/concept_bank')))
    paths=[GRAPH,bank/'topic_concept_map.json',bank/'m1/m1_s1_u01_concepts.json']
    return _load(str(GRAPH),str(bank),tuple(p.stat().st_mtime_ns for p in paths))


def read_problem(text):
    parsed=read_number_theory(text) or read_number_property(text)
    return parsed if parsed and parsed.type_code in SUPPORTED else None


def signature(text):
    parsed=read_problem(text)
    return parsed.key if parsed else None


def profile(text,code):
    parsed=read_problem(text)
    if not parsed or parsed.type_code!=code or code not in SUPPORTED or min(parsed.values)<2:
        return None
    powers=[_prime_powers(n) for n in parsed.values]
    largest=max(p for row in powers for p,_ in row)
    factors=max(sum(e for _,e in row) for row in powers)
    if largest>31 or factors>6 or len(set(parsed.values))!=len(parsed.values):
        return None
    given_factorization=any(c in text for c in ('^','×','*','²','³','⁴','⁵','⁶'))
    if given_factorization and code==LEAST_COMMON_MULTIPLE:
        return None  # Mixed factored/integer LCM prompts retain their DB form.
    return {'family':code,'goal':getattr(parsed,'goal','factor' if code==PRIME_FACTORIZATION else 'gcd'),
            'given_factorization':given_factorization if code in (DIVISORS,DIVISOR_COUNT,COMMON_DIVISORS) else False,'factor_count':factors,'distinct_primes':max(len(row) for row in powers),
            'prime_limit':7 if largest<=7 else 31,'number_count':len(parsed.values),
            'common_factors':sum(e for _,e in _prime_powers(gcd(*parsed.values))) if code in (GREATEST_COMMON_DIVISOR,COMMON_DIVISORS,LEAST_COMMON_MULTIPLE) and len(parsed.values)>1 else 0}


def policy(origin,previous,result,mode,review_round):
    chosen=dict(origin)
    chosen.update(previous or {})
    if mode=='review' and review_round==1:
        return dict(origin),'review_baseline'
    if result!='independent':
        return chosen,'maintain'
    if mode=='review' and review_round==3:
        if chosen['family'] in (DIVISORS,DIVISOR_COUNT,COMMON_DIVISORS) and chosen['factor_count']>1:
            chosen['given_factorization']=not chosen['given_factorization']
        return chosen,'change_presentation'
    if chosen['factor_count']<6:
        chosen['factor_count']+=1
        return chosen,'add_factor'
    if chosen['distinct_primes']<min(3,chosen['factor_count']):
        chosen['distinct_primes']+=1
        return chosen,'add_prime_kind'
    return chosen,'maintain_ceiling'


def _draw(rng,chosen):
    primes=rng.sample([p for p in PRIMES if p<=chosen['prime_limit']],chosen['distinct_primes'])
    exponents=[1]*len(primes)
    for _ in range(chosen['factor_count']-len(primes)):
        exponents[rng.randrange(len(primes))]+=1
    return prod(p**e for p,e in zip(primes,exponents))


def generate(*,code,origin,previous,result,mode,review_round,seen,seed,focus=()):
    graph=load_graph()
    if code not in SUPPORTED or origin.get('family')!=code:
        return None
    chosen,decision=policy(origin,previous,result,mode,review_round)
    if chosen['family']!=code:
        return None
    rng=random.Random(seed)
    used={signature(t) for t in seen}
    node=graph['types'][code]
    for _ in range(MAX_TRIES):
        values=tuple(_draw(rng,chosen) for _ in range(chosen['number_count']))
        if max(values)>MAX_VALUE or len(set(values))!=len(values):
            continue
        common=gcd(*values)
        if code in (GREATEST_COMMON_DIVISOR,COMMON_DIVISORS,LEAST_COMMON_MULTIPLE) and len(values)>1 and sum(e for _,e in _prime_powers(common))!=chosen['common_factors']:
            continue
        transfer=decision=='change_presentation'
        if code==PRIME_FACTORIZATION:
            target=(f'다음 수를 소인수분해하여라. {values[0]}' if transfer else f'{values[0]}을 소인수분해하시오.')
            answer=_prime_product(values[0])
            solution=[f'{values[0]}={answer}']
            template='NT-FACTOR'
        elif code==GREATEST_COMMON_DIVISOR:
            ordered=tuple(reversed(values)) if transfer else values
            target=', '.join(map(str,ordered))+'의 최대공약수를 구하시오.'
            answer=str(common)
            solution=[f'{n}={_prime_product(n)}' for n in ordered]+[f'최대공약수={common}']
            template='NT-GCD'
        elif code==LEAST_COMMON_MULTIPLE:
            ordered=tuple(reversed(values)) if transfer else values
            target='두 수 ' if len(values)==2 else '세 수 '
            target+=', '.join(map(str,ordered))+'의 최소공배수를 구하여라.'
            answer=str(lcm(*values))
            if int(answer)>MAX_VALUE:
                continue
            solution=[f'{n}={_prime_product(n)}' for n in ordered]+[f'최소공배수={answer}']
            template='NT-LCM'
        else:
            given=lambda n:_prime_product(n) if chosen['given_factorization'] else str(n)
            goal=chosen['goal']
            if code==COMMON_DIVISORS:
                if len(values)==1:
                    target=f'최대공약수가 {given(values[0])}인 두 자연수의 공약수'
                    basis=values[0]
                else:
                    target=('두 수 ' if len(values)==2 else '세 수 ')+', '.join(given(n) for n in values)+'의 공약수'
                    basis=common
                solution=[f'최대공약수={basis}',f'{basis}={_prime_product(basis) or 1}']
                template='NT-COMMON-DIVISORS'
            else:
                basis=values[0]
                target=f'{given(basis)}의 약수'
                solution=[f'{basis}={_prime_product(basis)}']
                template='NT-DIVISORS' if code==DIVISORS else 'NT-DIVISOR-COUNT'
            divisors=sorted(_divisors(basis))
            if goal=='count':
                target+='의 개수를 구하여라.'
                answer=str(len(divisors))
                formula='*'.join(f'({e}+1)' for _,e in _prime_powers(basis))
                solution.append(f'{formula}={answer}' if formula else answer)
            else:
                if len(divisors)>48:
                    continue
                target+='를 모두 구하여라.'
                answer=', '.join(map(str,divisors))
                solution.append(('공약수=' if code==COMMON_DIVISORS else '약수=')+answer)
        parsed=read_problem(target)
        if not parsed or parsed.type_code!=code or parsed.key in used or profile(target,code)!=chosen:
            continue
        problem={'schema_version':'verification-problem-v1','id':'generated','revision':VERSION,
                 'equation':target,'variable':'x','domain':'real','confirmed':True,'profile':NUMBER_THEORY_PROFILE if code in (PRIME_FACTORIZATION,GREATEST_COMMON_DIVISOR) else STRUCTURED_REASONING_PROFILE}
        work={'schema_version':'verification-work-v1','problem_id':'generated','problem_revision':VERSION,
              'steps':[{'id':str(i),'text':t,'state':'active','confirmed':True} for i,t in enumerate(solution)]}
        checked=verify(problem,work,require_reasoning=True)
        if checked['judgement']!='correct' or checked['completion']!='complete':
            continue
        ident='generated-number-theory:'+hashlib.sha256((VERSION+'|'+repr(parsed.key)).encode()).hexdigest()[:24]
        metadata={'version':VERSION,'template_id':template,'origin_profile':origin,'profile':chosen,
                  'concept_ids':node['concept_ids'],'graph_concepts':node['reachable_concepts'],
                  'required_concept_ids':graph['templates'][template]['required_concept_ids'],
                  'focus_concept_ids':[],'performance':result,'decision':decision,'reason':REASONS[decision],
                  'review_round':review_round if mode=='review' else None,'transfer':transfer,
                  'expected_answer':answer,'example_solution':solution}
        return {'id':ident,'source_question_id':ident,'type_code':code,'type_name':node['name'],
                'question_text':target,'target_text':target,'unit':(1,1,'01'),'adaptive':metadata}
    return None
