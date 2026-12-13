"""Bounded M1 algebra grammars with exact rational/polynomial verification.

Only explicit text conditions in registered grammars are accepted. Unreadable
photos, unspecified diagrams and other wordings remain on the existing route.
No model, answer guessing, eval, or changes to the concept bank are used here.
"""
from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
import json
from pathlib import Path
import re
from string import Formatter
from .core_m1 import CoreM1Problem, _polynomial
from .step_verifier import _ExpressionIssue, normalize_math_text

DATA = Path(__file__).with_name('m1_unit2_templates.json')

@lru_cache(maxsize=1)
def definitions():
    return json.loads(DATA.read_text(encoding='utf-8'))

UNIT2_TYPES = {r['code']: ((1,1,'03'), r['name'],
    '문장의 조건을 식으로 나타내고 계산 근거와 답을 차례로 적어 주세요.') for r in definitions()}

def tidy(s):
    return re.sub(r'\s+', '', normalize_math_text(str(s))).rstrip('.。')

def poly(s):
    return _polynomial(tidy(s))

def same(a,b):
    if tidy(a)==tidy(b): return True
    try: return poly(a)==poly(b)
    except (ValueError, ArithmeticError, IndexError): return False

def equation_key(s):
    if s.count('=')!=1: raise ValueError('One equality required')
    l,r=s.split('=')
    terms=dict(poly('('+l+')-('+r+')'))
    if not terms: return ()
    pivot=next(v for k,v in sorted(terms.items()) if v)
    return tuple((k,v/pivot) for k,v in sorted(terms.items()))

def equivalent_step(a,b):
    if tidy(a)==tidy(b): return True
    if '=' in a or '=' in b:
        try:
            # True but irrelevant identities are not acceptable proof steps.
            ka,kb=equation_key(a),equation_key(b)
            return bool(ka) and ka==kb
        except (ValueError,ArithmeticError,IndexError):return False
    return same(a,b)

def positive_integer(n,maximum=100000):
    if n.denominator!=1 or not 0<n<=maximum:raise ValueError('Impossible integral quantity')
    return n

def solve(code,n,variant='standard'):
    a,b,c,d=(n.get(k,F(v)) for k,v in [('A',3),('B',5),('C',7),('D',9)])
    k=int(code[-3:]); proof=[]; answer=None; kind='number'; variable='x'
    if k==2: proof=[f'{a}*x*x'];answer=f'{a}x^2';kind='omit'
    elif k==3: proof=[f'x/{a}'];answer=f'x/{a}';kind='omit'
    elif k==4: proof=[f'{a}*x/{b}'];answer=f'{a}x/{b}';kind='omit'
    elif k==5: proof=[f'{a}*x*x/{b}'];answer=proof[0];kind='expand'
    elif k==6:
        if b.denominator!=1 or not 0<=b<=9:raise ValueError('Not a digit')
        proof=['십의자리=10a',f'일의자리={b}'];answer=f'10a+{b}';kind='expression'
    elif k==7: proof=[f'남은개수=x-{a}'];answer=f'x-{a}';kind='expression'
    elif k==8: proof=[f'넓이=x*{a}'];answer=f'{a}x';kind='expression'
    elif k==9: proof=[f'거리={a}*x'];answer=f'{a}x';kind='expression'
    elif k==10: proof=[f'한명당양=x/{a}'];answer=f'x/{a}';kind='expression'
    elif k==11: proof=[f'기준정수=n',f'증가량={a}'];answer=f'n+{a}';kind='expression'
    elif k==12: proof=[f'공책값={a}x',f'연필값={b}y'];answer=f'{a}x+{b}y';kind='expression'
    elif k==13: proof=['1시간=60분',f'추가시간={a}'];answer=f'60x+{a}';kind='expression'
    elif k==19:proof=[f'y={a}*({c})+{b}'];answer=a*c+b
    elif k==20:proof=[f'총가격={a}x+{b}',f'{a}*({c})+{b}={a*c+b}'];answer=a*c+b
    elif k==26:proof=[f'{a}*(x+{b})={a}x+{a*b}'];answer=f'{a}x+{a*b}';kind='expression'
    elif k==31:proof=[f'a={a}',f'a*x+{b}*x=({a}+{b})*x'];answer=f'{a+b}x';kind='expression'
    elif k==34:proof=[f'a-{a}=0'];answer=a;variable='a'
    elif k==35:proof=[f'2*(x+{a})+2*(x+{b})=4x+{2*(a+b)}'];answer=f'4x+{2*(a+b)}';kind='expression'
    elif k==37:proof=[f'좌변={a}x+{b}'];answer=f'{c}';kind='number'
    elif k==39:proof=[f'a={a}',f'b={b}'];answer=f'a={a}, b={b}';kind='pair'
    elif k==41:proof=[f'x+{a}={b}',f'x+{a}-{a}={b}-{a}'];answer=b-a
    elif k==45:proof=[f'{a}x+{b}={c}',f'{a}x={c-b}'];answer=(c-b)/a
    elif k==46:proof=[f'a-{a}≠0'];answer=f'a≠{a}';kind='condition'
    elif k==53:proof=[f'{a}x+{b}={c}'];answer=(c-b)/a
    elif k==54:proof=[f'{a}x+{b}={c}'];answer=positive_integer((c-b)/a)
    elif k==55:
        if b<=0:raise ValueError('Positive absolute value magnitude required')
        proof=[f'x={a+b}',f'x={a-b}'];answer=', '.join(map(str,sorted((a+b,a-b))));kind='set'
    elif k==56:proof=[f'{a}x+{b}={c}x+{d}'];answer=(d-b)/(a-c)
    elif k==59:proof=[f'x={b+1}',f'{a}*({b+1})+a={c}'];answer=c-a*(b+1);variable='a'
    elif k==60:proof=[f'a={a}'];answer=a;variable='a'
    elif k==61:proof=[f'{a}x-{a}x=a-{b}',f'0=a-{b}'];answer=f'a≠{b}';kind='condition'
    elif k==65:
        one=positive_integer((c-a)/2);ten=positive_integer(one+a)
        if ten>9 or one>9:raise ValueError('Not a decimal digit')
        proof=[f'x+(x+{a})={c}',f'x={one}'];answer=10*ten+one
    elif k==66:
        x=positive_integer((a+b)/c-b);proof=[f'{a}+{b}={c}*(x+{b})'];answer=x
        if a<=x or a>120 or x>120 or not 1<c<=10:raise ValueError('Age conditions inconsistent')
    elif k==67:proof=[f'{a}x+{b}={c}'];answer=positive_integer((c-b)/a)
    elif k==68:proof=[f'{a}*x={b}'];answer=b/a
    elif k==69:
        if a<=b:raise ValueError('Decrease must be smaller than initial attendance')
        proof=[f'x+{b}-{c}={a}'];answer=positive_integer(a-b+c)
    elif k==70:proof=[f'x+{a}={b}'];answer=b-a
    elif k==71:proof=[f'{b}x={a*c}'];answer=a*c/b
    elif k==72:proof=[f'2*(x+{a})={b}'];answer=b/2-a
    elif k==74:
        if b>=100:raise ValueError('Discount outside percent domain')
        proof=[f'x*(1-{b}/100)={a}'];answer=a/(1-b/100)
    elif k==75:
        proof=[f'{a}*{b}=x*{c}'];answer=a*b/c
        if variant=='direct':proof=[f'{a}*y={b*c}'];answer=b*c/a;variable='y'
    elif k==76:proof=[f'{a}*x/2={b}'];answer=2*b/a
    elif k==77:
        if a>=b:raise ValueError('Proportion must be a proper fraction')
        proof=[f'x*{a}/{b}={c}'];answer=c*b/a
    elif k==78:
        if variant!='together' and b>=a:raise ValueError('Worked duration must be shorter than solo completion')
        proof=[f'{b}/{a}+x/{a}=1'];answer=a-b
        if variant=='together':proof=[f'x/{a}+x/{b}=1'];answer=a*b/(a+b)
    elif k==80:
        if a<=b:raise ValueError('Follower must be faster')
        proof=[f'{a}*x={b}*(x+{c})'];answer=b*c/(a-b)
    elif k==81:
        if a<=b:raise ValueError('Follower must be faster')
        proof=[f'({a}-{b})*x={c}'];answer=c/(a-b)
    elif k==82:proof=[f'({a}+{b})*x={c}'];answer=c/(a+b)
    elif k==83:
        if a<=b:raise ValueError('Still water speed must exceed current')
        proof=[f'({a}-{b})*x={c}'];answer=c/(a-b)
        if variant=='downstream':proof=[f'({a}+{b})*x={c}'];answer=c/(a+b)
    elif k==84:
        if not 0<a<b<100:raise ValueError('Dilution percentages inconsistent')
        proof=[f'{b}*{c}={a}*({c}+x)'];answer=c*(b-a)/a
        if variant=='evaporation':proof=[f'{a}*{c}={b}*({c}-x)'];answer=c*(b-a)/b
    elif k==85:
        if not 0<a<b<100:raise ValueError('Salt addition percentages inconsistent')
        proof=[f'{a}*{c}+100*x={b}*({c}+x)'];answer=c*(b-a)/(100-b)
    elif k==86:
        if not 0<a<c<b<100:raise ValueError('Mixture concentration must be intermediate')
        proof=[f'{a}*{d}+{b}*x={c}*({d}+x)'];answer=d*(c-a)/(b-c)
    elif k==87:
        if not 1<=a<=11:raise ValueError('Hour outside clock range')
        proof=[f'6x=30*{a}+x/2'];answer=60*a/11
        if not 0<answer<60:raise ValueError('Meeting outside requested hour')
    elif k==88:proof=[f'{a}+{b}*(x-1)={c}'];answer=positive_integer((c-a)/b+1)
    else:raise ValueError('Unregistered unit 2 type')
    if answer is None:raise ValueError('Answer missing')
    if isinstance(answer,F) and abs(answer)>1000000:raise ValueError('Answer outside checked bounds')
    if k in (68,70,72,74,75,76,77,78,80,81,82,83,84,85,86) and answer<=0:raise ValueError('Nonpositive physical quantity')
    return tuple(proof),str(answer),kind,variable

@dataclass(frozen=True)
class Unit2Problem(CoreM1Problem):
    source_text: str
    type_code: str
    values: tuple
    proof: tuple[str,...]
    answer: str
    kind: str
    variable: str
    relation: str='standard'
    @property
    def key(self):return self.type_code,self.relation,self.values
    @property
    def values_dict(self):return dict(self.values)
    @property
    def instruction(self):return UNIT2_TYPES[self.type_code][2]
    @property
    def explanation(self):return ' → '.join((*self.proof,self.answer))
    @property
    def example_solution(self):return [*self.proof,self.answer]
    @property
    def goal(self):return self.kind+':'+self.relation
    def help(self,verification,action):
        if action=='answer':return self.explanation
        # Explicit help gives the actual model; wrong-submit responses stay neutral.
        return '문제의 조건을 다음처럼 식으로 연결해 보세요: '+self.proof[0]
    def _answer(self,work):
        if self.kind=='set':
            try:return {F(v.removeprefix('x=')) for v in work.split(',')}=={F(v.strip()) for v in self.answer.split(',')}
            except ValueError:return False
        if self.kind=='pair':
            try:
                rows=[part.split('=') for part in work.split(',')]
                return len(rows)==2 and {v:F(n) for v,n in rows}=={'a':F(self.values_dict['A']),'b':F(self.values_dict['B'])}
            except (ValueError,ArithmeticError):return False
        if self.kind=='condition':return tidy(work).replace('!=','≠')==tidy(self.answer)
        if self.kind=='omit' and ('*' in work or '÷' in work):return False
        if self.kind=='expand' and ('*' not in work or '^' in work):return False
        if self.kind=='number':
            units={19:'원',20:'원',37:'',54:'번째',65:'',66:'세',67:'개',68:'시간',69:'명',70:'cm',72:'cm',74:'원',76:'cm',77:'L',78:'시간',80:'시간',81:'시간',82:'시간',83:'시간',84:'g',85:'g',86:'g',87:'분',88:'번째'}
            unit=units.get(int(self.type_code[-3:]),'')
            if unit:work=work.removesuffix('('+unit+')').removesuffix(unit)
            work=re.sub(r'^'+self.variable+r'=', '',work)
        return same(work,self.answer)
    def check_step(self,text,resolved,*,require_reasoning=False):
        work=tidy(text)
        work=re.sub(r'^(?:정답|답)(?:은|는)?[:=]', '',work)
        if self._answer(work) and not (self.kind=='omit' and '÷' in text):
            if require_reasoning and 'unit2_evidence' not in resolved:
                if any(tidy(work)==tidy(p) for p in self.proof):resolved.add('unit2_evidence')
                return True,False,'unit2_evidence_required',self.instruction
            return True,True,'unit2_complete','조건과 답을 확인했어요.'
        for expected in self.proof:
            if equivalent_step(work,expected):
                resolved.add('unit2_evidence')
                if self.kind=='pair':
                    resolved.add('unit2:'+expected.split('=')[0])
                    if {'unit2:a','unit2:b'}<=resolved:return True,True,'unit2_complete','두 상수를 모두 확인했어요.'
                return True,False,'unit2_evidence','조건을 확인했어요. 답까지 정리해 주세요.'
        # Accept a student's equivalent linear equation only when it has the same
        # unique root as the model; an unrelated true equality is never evidence.
        if self.kind=='number' and '=' in work:
            for expected in self.proof:
                if re.search('[a-zA-Z]',expected) and equivalent_step(work,expected):
                    resolved.add('unit2_evidence')
                    return True,False,'unit2_evidence','풀이를 확인했어요.'
        return False,False,'unit2_condition_changed','입력한 줄의 조건이나 계산을 다시 확인해 주세요.'

@lru_cache(maxsize=1)
def grammars():
    result=[]
    for row in definitions():
        for template in row['texts']:
            pattern='';seen=set()
            for literal,field,_,_ in Formatter().parse(tidy(template)):
                pattern+=re.escape(literal)
                if field:
                    pattern+=(rf'(?P={field})' if field in seen else rf'(?P<{field}>[0-9]{{1,4}}(?:\.[0-9]{{1,3}})?)')
                    seen.add(field)
            result.append((row['code'],re.compile(pattern),template))
    return result

def read_unit2(text):
    if not isinstance(text,str) or len(text)>5000:return None
    try:
        body=tidy(text)
    except _ExpressionIssue:
        # Let the relevant problem reader request clarification for ambiguous notation.
        return None
    for code,pattern,template in grammars():
        if m:=pattern.fullmatch(body):
            try:
                values={k:F(v) for k,v in m.groupdict().items()}
                variant=('direct' if code=='7103075' and '정비례' in body else
                         'together' if code=='7103078' and '함께' in body else
                         'downstream' if code=='7103083' and '내려' in body else
                         'evaporation' if code=='7103084' and '증발' in body else 'standard')
                proof,answer,kind,variable=solve(code,values,variant)
                return Unit2Problem(text,code,tuple(sorted(values.items())),proof,answer,kind,variable,variant)
            except (ValueError,ZeroDivisionError,OverflowError):return None
    return None

def matches_unit2_answer(problem,answer):
    if not isinstance(answer,(list,tuple)):answer=[answer]
    resolved=set();completed=False
    for step in answer:
        good,completed,*_=problem.check_step(str(step),resolved)
        if not good:return False
    return completed


def repair_candidate(text,code,rng):
    """Construct integral-count/concentration parameters before the proof gate.

    This is not answer guessing or a relaxed verifier: the adjusted prompt is
    parsed again and must retain all requested widths and semantic constraints.
    """
    body=tidy(text)
    for c,pattern,template in grammars():
        if c!=code:continue
        m=pattern.fullmatch(body)
        if not m:continue
        v={k:F(x) for k,x in m.groupdict().items()}
        change={};k=int(code[-3:])
        if k==65 and 1<=v['A']<=8:
            one=rng.randint(1,9-int(v['A']))
            change['C']=2*one+v['A']
        elif k in (54,67):change['C']=v['A']*rng.randint(1,9)+v['B']
        elif k==66:change['A']=v['C']*(rng.randint(1,40)+v['B'])-v['B']
        elif k==85:change['C']=100-v['B']
        elif k==86 and v['B']>v['C']:change['D']=(v['B']-v['C'])*rng.randint(2,20)
        v.update(change)
        if any(value.denominator!=1 for value in v.values()):return text
        return template.format(**{field:str(value) for field,value in v.items()})
    return text
