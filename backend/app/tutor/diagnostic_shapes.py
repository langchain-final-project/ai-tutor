"""Reviewed answer-only diagnostic forms. Inputs are frozen typed specs, not prose.

These forms do not change the tutor's readers, step verification, or review policy.
Each draw constructs conditions and an exact answer together, then checks the
conditions before returning it. No student answer is used to build a question.
"""
from fractions import Fraction as F
from math import gcd, lcm, isqrt, ceil, floor
import random
import re

from .step_verifier import expression_value, _equation, _equation_sides, verify
from .number_theory import _prime_powers, _prime_product, _is_prime

VERSION = 'diagnostic-shapes-v1'
NUMBER = re.compile(r'(?<![A-Za-z0-9])\d+(?:\.\d+)?')


def number(rng, literal):
    """Preserve sign and integer/decimal/fraction representation of an operand."""
    s = str(literal); original = F(s); sign = -1 if original < 0 else 1
    if not original:
        return '0'
    if '.' in s:
        places = len(s.split('.')[1]); scale = 10 ** places
        units = max(1, round(abs(original) * scale))
        options = [n for n in range(max(1, units // 2), units * 3 // 2 + 2) if n % scale]
        return f'{sign * rng.choice(options) / scale:.{places}f}'
    if '/' in s:
        n, d = abs(original.numerator), original.denominator
        options = [(a, b) for a in range(max(1, n-2), n+3)
                   for b in range(max(2, d-1), d+2) if a % b]
        a, b = rng.choice(options)
        return str(sign*a) + '/' + str(b)
    n = abs(original.numerator)
    return str(sign * rng.randint(max(1, n*2//3), max(2, n*4//3)))


def expression(rng, source):
    def replace(match):
        literal = match[0]
        if literal in ('0', '1'):
            return literal
        if re.search(r'/\s*\(?\s*$', source[:match.start()]):
            return str(rng.randint(max(2,int(literal)*2//3),max(2,int(literal)*4//3)))
        return number(rng, literal)
    return NUMBER.sub(replace, source)


def factor_values(rng, values):
    primes = sorted({p for v in values for p, _ in _prime_powers(v)})
    replacements = sorted(rng.sample([2, 3, 5, 7, 11, 13], len(primes)))
    mapping = dict(zip(primes, replacements))
    result = []
    for value in values:
        n = 1
        for p, e in _prime_powers(value):
            n *= mapping[p] ** max(1, min(4, e + rng.choice((-1, 0, 0, 1))))
        result.append(n)
    if max(result) > 30000 or len(set(result)) != len(result):
        raise ValueError('Number-theory draw outside reviewed bounds')
    return result


def draw(spec, seed):
    rng = random.Random(seed)
    kind = spec['kind']
    mode = spec.get('mode')
    if kind == 'expression':
        text = expression(rng, spec['expression'])
        answer = expression_value(text, '')[1]
        return f'다음을 계산하시오. {text}', str(answer), [f'{text}={answer}']
    if kind == 'selection_sum':
        literals = [number(rng,n) for n in spec['values']]
        values = list(map(F,literals))
        if spec['rule']=='prime':
            selected=[v for v in values if v.denominator==1 and v>1 and _is_prime(int(v))]
            condition='소수'
        else:
            selected=[v for v in values if v.denominator!=1]
            condition='정수가 아닌 유리수'
        if spec.get('positive'):
            selected=[v for v in selected if v>0];condition='양수인 '+condition
        if spec.get('largest'):
            count=spec['largest']
            if len(set(selected))<count:raise ValueError('Need enough distinct selected numbers')
            selected=sorted(set(selected),reverse=True)[:count]
            condition+=f' 중 큰 수 {count}개'
        if not selected:
            raise ValueError('Need at least one selected operand')
        return '다음 수 중 '+condition+'를 모두 골라 그 합을 구하시오.\n'+', '.join(literals),str(sum(selected,F(0))),[
            '선택한 수: '+', '.join(map(str,selected)), '합='+str(sum(selected,F(0)))]
    if kind == 'coprime_range':
        reference=int(number(rng,spec.get('reference',15)));upper=rng.randint(20,35)
        lower=rng.randint(3,10) if spec.get('interval') else 1
        values=[n for n in range(lower,upper+1) if gcd(n,reference)==1]
        goal='합' if mode=='sum' else '개수';answer=sum(values) if mode=='sum' else len(values)
        return f'{lower} 이상 {upper} 이하의 자연수 중 {reference}와 서로소인 수의 {goal}을 구하시오.',str(answer),[
            '서로소인 수: '+', '.join(map(str,values)),f'{goal}={answer}']
    if kind == 'square_bound':
        n=int(number(rng,spec.get('value',60)));factor=1
        for p,e in _prime_powers(n):
            if e%2:factor*=p
        lower=spec.get('lower',10)
        t=max(1,isqrt(max(1,(lower+factor-1)//factor))-1)
        while factor*t*t<lower:t+=1
        answer=factor*t*t
        assert isqrt(n*answer)**2==n*answer and answer>=lower
        return f'{n}에 자연수 a를 곱하여 어떤 자연수의 제곱이 되게 하려고 한다. a가 {lower} 이상일 때 가장 작은 a를 구하시오.',str(answer),[
            f'{n}의 소인수분해: {_prime_product(n)}',f'a={factor}*k^2 형태예요.',f'조건을 만족하는 최소 a={answer}']
    if kind == 'square_completion':
        original=spec['value'];powers=_prime_powers(original)
        choices=[]
        for n in range(max(2,original//2),original*2+1):
            p=_prime_powers(n)
            if len(p)==len(powers) and abs(sum(e for _,e in p)-sum(e for _,e in powers))<=2:
                k=1
                for prime,e in p:
                    if e%2:k*=prime
                if k>1:choices.append((n,k))
        n,answer=rng.choice(choices)
        if mode=='divide':
            text=f'{n}을 자연수 a로 나누어 어떤 자연수의 제곱이 되게 하려고 한다. 가장 작은 a를 구하시오.'
            assert n%answer==0 and isqrt(n//answer)**2==n//answer
        elif mode=='equation':
            text=f'{n}*a가 어떤 자연수의 제곱일 때 가능한 가장 작은 자연수 a를 구하시오.'
        else:text=f'{n}에 자연수 a를 곱하여 어떤 자연수의 제곱이 되게 하려고 한다. 가장 작은 a를 구하시오.'
        assert isqrt(n*answer)**2==n*answer
        return text,str(answer),[f'{n}={_prime_product(n)}',f'지수가 홀수인 소인수의 곱={answer}']
    if kind == 'interval_count':
        a,b=sorted(F(number(rng,n)) for n in spec['bounds'])
        values=[n for n in range(ceil(a),floor(b)+1) if a<n<=b]
        if spec.get('even'):values=[n for n in values if n%2==0]
        if b-a>50:raise ValueError('Bounded counting interval required')
        goal='짝수인 정수' if spec.get('even') else '정수'
        return f'{a}<x<={b}을 만족하는 {goal} x의 개수를 구하시오.',str(len(values)),[
            '조건을 만족하는 수: '+', '.join(map(str,values)),f'개수={len(values)}']
    if kind == 'multiples_count':
        values=factor_values(rng,spec.get('values',[12,18]));multiple=lcm(*values)
        if multiple>2000:raise ValueError('Keep the common-multiple task bounded')
        lower=multiple+rng.randint(1,multiple);upper=lower+multiple*rng.randint(2,5)
        selected=[n for n in range(lower,upper+1) if n%multiple==0]
        given=f'두 자연수의 최소공배수가 {multiple}이다.' if spec.get('given') else '두 자연수는 '+', '.join(map(str,values))+'이다.'
        return given+f' {lower} 이상 {upper} 이하인 두 수의 공배수의 개수를 구하시오.',str(len(selected)),[
            f'최소공배수={multiple}','범위의 공배수: '+', '.join(map(str,selected)),f'개수={len(selected)}']
    if kind == 'derived_pair':
        A,B,C,D=(F(number(rng,n)) for n in spec['values'])
        a=A-B;b=C+D;c=a-b;answer=a+c
        return f'({A})보다 ({B})만큼 작은 수를 a, ({C})보다 ({D})만큼 큰 수를 b라 하자. c=a-b일 때 a+c를 구하시오.',str(answer),[
            f'a={A}-({B})={a}',f'b={C}+({D})={b}',f'c=a-b={c}',f'a+c={answer}']
    if kind == 'defined_pair':
        A,B,C,D=(F(number(rng,n)) for n in spec['values'])
        a=A+B if spec['a_op']=='+' else A-B
        b=C+D if spec['b_op']=='+' else C-D
        answer=a+b if spec['goal']=='+' else a-b
        a_word='큰' if spec['a_op']=='+' else '작은';b_word='큰' if spec['b_op']=='+' else '작은'
        if mode=='table':
            text=f'조건표\na: ({A})보다 ({B})만큼 {a_word} 수\nb: ({C})보다 ({D})만큼 {b_word} 수\na{spec["goal"]}b의 값을 구하시오.'
        else:text=f'({A})보다 ({B})만큼 {a_word} 수를 a, ({C})보다 ({D})만큼 {b_word} 수를 b라 할 때 a{spec["goal"]}b의 값을 구하시오.'
        return text,str(answer),[f'a={A}{spec["a_op"]}({B})={a}',f'b={C}{spec["b_op"]}({D})={b}',f'a{spec["goal"]}b={answer}']
    if kind == 'absolute_interval':
        inner=rng.randint(1,4);outer=inner+rng.randint(2,5)
        bound=F(outer*2+1,2) if spec.get('fraction') else F(outer)
        values=[n for n in range(-ceil(bound),ceil(bound)+1) if inner<abs(n)<=bound]
        if spec.get('negative'):values=[n for n in values if n<0]
        sign='음의 정수' if spec.get('negative') else '정수'
        return f'{inner}<|x|<={bound}을 만족하는 {sign} x의 개수를 구하시오.',str(len(values)),[
            '조건을 만족하는 수: '+', '.join(map(str,values)),f'개수={len(values)}']
    if kind == 'wrong_twice':
        a,b,c=(F(number(rng,n)) for n in spec['values'])
        original=c+a-b;answer=original+a-b
        assert original-a+b==c
        return f'어떤 수에 ({a})를 더하고 ({b})를 빼어야 할 것을, ({a})를 빼고 ({b})를 더했더니 ({c})가 되었다. 바르게 계산한 값을 구하시오.',str(answer),[
            f'원래 수={c}+({a})-({b})={original}',f'바른 계산={original}+({a})-({b})={answer}']
    if kind == 'equation':
        text = expression(rng, spec['equation'])
        root = _equation(text, 'x')['root']
        if root is None or abs(root) > 100 or root.denominator > 120:
            raise ValueError('Unbounded or nonunique equation')
        if (root.denominator != 1) != spec.get('fractional_answer', False):
            raise ValueError('Keep the original answer representation')
        a, b = _equation_sides(text, 'x')
        coefficient, constant = a.coefficient-b.coefficient, b.constant-a.constant
        steps = [f'({coefficient})*x={constant}', f'x={root}']
        problem = {'schema_version':'verification-problem-v1', 'id':'diagnostic-shape',
            'revision':VERSION, 'equation':text, 'variable':'x', 'domain':'real',
            'confirmed':True, 'profile':'linear-equation-v1'}
        checked = verify(problem, {'schema_version':'verification-work-v1',
            'problem_id':problem['id'], 'problem_revision':VERSION,
            'steps':[{'id':str(i), 'text':s, 'state':'active', 'confirmed':True} for i,s in enumerate(steps)]})
        if checked['judgement'] != 'correct' or checked['completion'] != 'complete':
            raise ValueError('Equation proof failed')
        if spec.get('blank'):
            return '다음 등식을 만족하는 빈칸의 수를 구하시오. '+text.replace('x', r'\square'),str(root),steps
        return f'다음 일차방정식을 풀어라. {text}', f'x={root}', steps
    if kind == 'absolute_selection':
        literals = [number(rng, n) for n in spec['values']]
        values = list(map(F, literals)); magnitudes = list(map(abs, values))
        if len(set(magnitudes)) != len(values):
            raise ValueError('Ambiguous absolute-value selection')
        large, small = spec.get('large', 1), spec.get('small', 1)
        if large + small > len(values):
            raise ValueError('Overlapping selection')
        ordered = sorted(range(len(values)), key=lambda i: abs(values[i]))
        chosen = ordered[:small] + ordered[-large:]
        answer = sum((values[i] for i in chosen), F(0))
        high = '가장 큰 수' if large == 1 else f'큰 순서대로 {large}개의 수'
        low = '가장 작은 수' if small == 1 else f'작은 순서대로 {small}개의 수'
        text = f'다음 수 중 절댓값이 {high}와 절댓값이 {low}를 골라, 고른 원래 수들을 모두 더하시오.\n' + ', '.join(literals)
        return text, str(answer), ['절댓값의 크기로 고른 원래 수: '+', '.join(literals[i] for i in chosen),
                                  '고른 수의 합='+str(answer)]
    if kind == 'integer_range_sum':
        a, b = sorted([F(number(rng, n)) for n in spec['bounds']])
        values = [n for n in range(ceil(a), floor(b)+1) if a < n < b]
        if not values or len(values) > 40:
            raise ValueError('Empty or oversized interval')
        if mode == 'negative':
            values = [n for n in values if n < 0]
        if mode == 'absolute_two':
            ordered = sorted(values, key=lambda n: abs(n), reverse=True)
            if len(ordered) < 2 or len(ordered)>2 and abs(ordered[1])==abs(ordered[2]):
                raise ValueError('Ambiguous selection')
            values = ordered[:2]
        qualifier = {'negative':'음의 정수', 'absolute_two':'정수 중 절댓값이 큰 두 수'}.get(mode, '모든 정수')
        return f'두 수 {a}와 {b} 사이에 있는 {qualifier}의 합을 구하시오.', str(sum(values)), [
            '조건을 만족하는 수: '+', '.join(map(str, values)), '합='+str(sum(values))]
    if kind == 'common_divisors':
        values = factor_values(rng, spec['values'])
        common = gcd(*values)
        if spec.get('given_gcd'):
            common = values[0]
            given = _prime_product(common) if spec.get('factored', [False])[0] else str(common)
            text = f'최대공약수가 {given}인 두 자연수의 공약수의 개수를 구하시오.'
        else:
            display = [_prime_product(n) if f else str(n) for n,f in zip(values,spec.get('factored',[False]*len(values)))]
            goal = '공약수의 개수' if mode == 'count' else '최대공약수'
            text = ', '.join(display)+f'의 {goal}를 구하시오.'
        answer = 1
        for _, e in _prime_powers(common):
            answer *= e+1
        if mode != 'count':
            answer = common
        return text, str(answer), [f'최대공약수={common}', f'정답={answer}']
    if kind == 'product_relation':
        g = int(number(rng, spec.get('gcd', 6)))
        if spec.get('cofactors'):
            u,v=spec['cofactors']
        else:u, v = rng.randint(2, 7), rng.randint(3, 9)
        if gcd(u, v) != 1:
            raise ValueError('Cofactors must be coprime')
        a, b = g*u, g*v; multiple = lcm(a,b); product = a*b
        if spec.get('source_product') and len(str(product))!=len(str(spec['source_product'])):
            raise ValueError('Keep source product magnitude')
        assert gcd(a,b)==g and product==g*multiple
        if mode == 'gcd':
            text=f'두 자연수의 곱이 {product}이고 최소공배수가 {multiple}일 때 최대공약수를 구하시오.'; answer=g
        elif mode == 'lcm':
            text=f'두 자연수의 곱이 {product}이고 최대공약수가 {g}일 때 최소공배수를 구하시오.'; answer=multiple
        elif mode == 'product':
            text=f'두 자연수의 최대공약수가 {g}, 최소공배수가 {multiple}일 때 두 수의 곱을 구하시오.'; answer=product
        else:
            goal = '다른 수' if mode=='other' else '두 수의 합'
            text=f'두 자연수의 최대공약수가 {g}, 최소공배수가 {multiple}이고 한 수가 {a}일 때 {goal}를 구하시오.'
            answer=b if mode=='other' else a+b
        return text,str(answer),[f'두 수의 곱={g}*{multiple}={product}',f'정답={answer}']
    if kind == 'remainder':
        divisors = sorted(rng.sample(range(4, 11), len(spec['divisors'])))
        gap = spec.get('gap',1); multiple=lcm(*divisors)
        original_multiple=lcm(*spec['divisors'])
        if not original_multiple/2<=multiple<=original_multiple*2:
            raise ValueError('Preserve comparable remainder conditions')
        lower=spec.get('lower',0)
        answer=multiple*max(1,(lower+gap)//multiple+1)-gap
        assert answer>lower and all(answer%d==d-gap for d in divisors)
        conditions='\n'.join(f'조건 {i+1}: 구하는 수를 {d}로 나눈 나머지는 {d-gap}이다.' for i,d in enumerate(divisors))
        prefix=f'{lower}보다 큰 ' if lower else ''
        return f'{conditions}\n조건을 모두 만족하는 {prefix}가장 작은 자연수를 구하시오.',str(answer),[
            f'구하는 수에 {gap}을 더하면 {divisors}의 공배수예요.',f'최소공배수={multiple}',f'정답={answer}']
    if kind == 'midpoint':
        a,b = sorted(int(number(rng,n)) for n in spec['points'])
        if a==b:
            raise ValueError('Distinct endpoints needed')
        center=F(a+b,2)
        if mode=='right':
            text=f'수직선 위에서 A({a})와 B에서 같은 거리에 있는 점은 M({center})이다. B의 좌표를 구하시오.'; answer=str(b)
        elif mode=='ends':
            text=f'수직선 위에서 A와 B 사이의 거리는 {b-a}이고 중점은 M({center})이다. A가 B보다 왼쪽에 있을 때 A, B의 좌표를 순서대로 쓰시오.'; answer=f'({a}, {b})'
        else:
            if not spec.get('half') and center.denominator!=1:
                raise ValueError('Preserve integer midpoint')
            text=f'수직선 위의 두 점 A({a}), B({b})에서 같은 거리에 있는 점 M의 좌표를 구하시오.'; answer=str(center)
        return text,answer,[f'중점=({a}+{b})/2={center}',f'정답={answer}']
    if kind == 'axis_parameter':
        a,b = rng.randint(-5,5),rng.randint(-5,5)
        k,h=rng.randint(2,5),rng.randint(2,5)
        if mode=='both':
            text=f'점 A(a+2, {k}a+({-k*a}))는 x축 위에, 점 B({h}b+({-h*b}), b-1)는 y축 위에 있다. a+b의 값을 구하시오.';answer=a+b
            steps=[f'{k}a+({-k*a})=0, a={a}',f'{h}b+({-h*b})=0, b={b}',f'a+b={answer}']
        else:
            text=f'점 A(a+2, {k}a+({-k*a}))가 x축 위에 있을 때 a의 값을 구하시오.';answer=a
            steps=[f'x축 위의 점은 y좌표가 0이에요.',f'{k}a+({-k*a})=0',f'a={a}']
        return text,str(answer),steps
    if kind == 'inverse_transfer':
        x,y = (F(number(rng,n)) for n in spec['point'])
        if not x or not y:
            raise ValueError('Nonzero inverse proportion')
        a=x*y; other=rng.randint(2,8)
        if mode=='two':
            third=other+1;answer=a/other+a/third
            text=f'반비례 y=a/x의 그래프가 점 ({x}, {y})를 지난다. x={other}일 때의 y와 x={third}일 때의 y의 합을 구하시오.'
        else:
            answer=a/other
            text=f'반비례 y=a/x의 그래프가 점 ({x}, {y})를 지난다. x={other}일 때의 y를 구하시오.'
        return text,str(answer),[f'a={x}*({y})={a}',f'조건에 대입한 답={answer}']
    raise ValueError('Unknown reviewed diagnostic form')
