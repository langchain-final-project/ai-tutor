"""Explicit exact-work adapters; unknown classes are never guessed or sent to a model."""
from collections import Counter
from fractions import Fraction
import re

from .problem_target import prepare_target
from .session_service import run_turn, _linear_text
from .step_verifier import expression_value, _equation
from .number_theory import _prime_product
from .number_properties import _divisors
from .algebra_practice import _spelling


class NoModel:
    def generate(self,*args,**kwargs):
        raise ValueError('Generation must have a verified non-model solution')


def answer_text(value):
    if isinstance(value,(tuple,list,set,frozenset)):
        return ', '.join(str(x) for x in sorted(value)) or '없음'
    return str(value)


def semantic(prepared):
    p=prepared.problem
    name=type(p).__name__
    result=[prepared.learning_type_code,prepared.analysis['status'],name]
    for attr in ('goal','kind','asked','count','counting','direction','unit','integer_sign','ascending','inclusions','asks_round_trip'):
        if hasattr(p,attr):
            value=getattr(p,attr)
            if isinstance(value,(str,int,bool,type(None),tuple)):
                result.append([attr,value])
    if name=='Substitution':
        result.append(['bindings',[(k,v.denominator!=1,v<0) for k,v in p.values.items()]])
    if name=='ConsecutiveSum':
        result.append(['count',len(p.numbers)])
    if name=='LikeTermsProblem':
        result.append(['reference',p.reference])
    if name=='NumberPropertyProblem':
        result.append(['count',len(p.values)])
        if p.type_code=='7101005':
            from .number_theory import _prime_powers
            result.append(['distinct_prime_count',len(_prime_powers(p.basis))])
        if p.type_code=='7101008':
            from .number_theory import _prime_powers
            result.append(['parities',sorted(e%2 for _,e in _prime_powers(p.basis))])
    if name=='CoprimePractice':
        result.append(['range',p.base is not None])
    def number_shape(value):
        if isinstance(value,(int,Fraction)):
            n=Fraction(value)
            return [n.denominator!=1,(n>0)-(n<0)]
        if isinstance(value,(tuple,list)) and all(isinstance(n,(int,Fraction)) for n in value):
            return [number_shape(n) for n in value]
        return None
    shape=None
    if prepared.analysis['status'] in {'integer_arithmetic','rational_arithmetic'}:
        shape=number_shape(expression_value(prepared.analysis['normalized_text'],'x')[1])
    elif prepared.analysis['status']=='linear_expression':
        expression=prepared.analysis['normalized_text']
        variable=next(iter(set(re.findall('[A-Za-z]',expression))))
        shape=number_shape(expression_value(expression,variable))
    elif name=='Unit2Problem' and p.kind=='number':
        shape=number_shape(Fraction(p.answer))
    elif name=='NumberComparison':
        shape=number_shape(_equation(p.equation,'x')['root'])
    elif name in {'Substitution','NumberProblem','LinearTransform','ExpressionRecovery','ConsecutiveSum','SignedQuantity','RoundTripSpeed','GcdLcmProduct'}:
        shape=number_shape(p.answer)
    elif name=='OrderProblem' and p.type_code=='7102025':
        shape=number_shape(p.answer)
    if shape is not None:
        result.append(['answer_number_shape',shape])
    if name=='RoundTripSpeed':
        result.append(['one_way_shape',number_shape(p.one_way)])
    if name=='LinearTransform' and p.given:
        result.append(['given_number_shape',number_shape(p.given[1])])
    # JSON makes tuple/list representation identical after persistence.
    import json
    return json.loads(json.dumps(result,ensure_ascii=False))


def solution(target):
    prepared=prepare_target(target)
    p=prepared.problem
    status=prepared.analysis['status']
    name=type(p).__name__
    if status in {'integer_arithmetic','rational_arithmetic'}:
        equation=prepared.analysis['normalized_text']
        result=expression_value(equation,'x')[1]
        return [f'{equation}={result}']
    if status=='linear_expression':
        equation=prepared.analysis['normalized_text']
        variable=next(iter(set(re.findall('[A-Za-z]',equation))))
        a,b=expression_value(equation,variable)
        return [f'{equation}={_linear_text(a,b,variable)}']
    if name=='SystemSetupProblem':
        # The original task asks for the two conditions, not their solution.
        return list(p.equations)
    if name=='WeightedCountProblem':
        indices=range(2) if p.asked is None else (p.asked,)
        answer=', '.join(f'{p.labels[i]} {p.answers[i]}{p.unit}' for i in indices)
        return [*p.equations,answer]
    if name=='LinearSystem':
        (a,b,c),(d,e,f)=p.rows
        isolation = f'y=(({c})-({a})x)/({b})' if b else f'x=(({c})-({b})y)/({a})'
        return [*p.equations,isolation,f'({a*e-d*b})x={c*e-f*b}',f'x={p.answers[0]}',f'y={p.answers[1]}']
    if name in {'GraphProblem','ExtendedLineProblem'} and str(prepared.learning_type_code).startswith('8105'):
        from .m2_functions import native_function_solution
        return native_function_solution(p)
    if name=='FunctionTask' or name in {'StraightLineDrawing','AxisParallelDrawing','FunctionLineDrawing','FunctionAxisDrawing'} and str(prepared.learning_type_code).startswith('8105'):
        from .m2_functions import function_solution
        return function_solution(p)
    if name=='SystemTask':
        return p.example_solution
    if name=='InequalityTask':
        return p.example_solution
    if name=='LinearInequality':
        from .m2_inequalities import native_solution
        return native_solution(p)
    if name=='RayDrawing' and prepared.learning_type_code=='8103013':
        import json
        boundary,relation=p.inequality.original.solution
        return [f'x{relation}{boundary}', '@drawing '+json.dumps({'endpoint':str(boundary),'closed':'=' in relation,'direction':'right' if relation.startswith('>') else 'left'})]
    if name=='ProportionTask':
        return p.example_solution
    if name=='StraightLineDrawing' and prepared.learning_type_code=='7104015':
        import json
        a=p.slope
        return [f'x=1,y={a}', '@drawing '+json.dumps({'points':[['0','0'],['1',str(a)]]})]
    if name=='CurveDrawing' and prepared.learning_type_code=='7104026':
        import json
        points=p.model_points();x,y=points[-1]
        return [f'x={x},y={y}', '@drawing '+json.dumps({'points':[[str(x),str(y)] for x,y in points],'connection':'separated','break_x':'0'})]
    if name=='CoordinateTask':
        return p.example_solution
    if name in {'CoordinatePointDrawing','PointDrawing'} and prepared.learning_type_code in {'7104003','7104005'}:
        import json
        return ['@drawing '+json.dumps({'points':{label:[str(x),str(y)] for label,(x,y) in p.points}})]
    if name=='CoordinateProblem':
        from .coordinate_problem import QUADRANT_TYPE,SIGNS_TYPE
        if p.expression:return [str(p.answers[0])]
        if p.type_code in {QUADRANT_TYPE,SIGNS_TYPE}:
            if len(p.answers)==1:return [f'제{p.answers[0]}사분면' if p.answers[0] else '사분면에 속하지 않음']
            return [', '.join('양수' if a>0 else '음수' for a in p.answers)]
        return ['('+', '.join(map(str,p.answers))+')']
    if name=='Unit2Problem':
        return p.example_solution
    if name=='Substitution':
        return [p.substituted,str(p.answer)]
    if name=='OrderProblem':
        if p.type_code=='7102013':
            return [f'{p.values[0]}{p.answer}{p.values[1]}']
        if p.type_code=='7102025' and p.expression:
            bindings=dict(zip('ab',(v+offset for v,offset in zip(p.values,p.offsets))))
            return [f'{k}={v}' for k,v in bindings.items()]+[str(p.answer)]
        return [str(p.answer)]
    if name=='ExpressionRecovery':
        recovered=_linear_text(*p.recovered,p.variable)
        final=_linear_text(*p.answer,p.variable)
        return [recovered,final] if recovered!=final else [final]
    if name=='LinearTransform':
        steps=[]
        if p.first_equation:
            steps.extend([p.first_equation,f'{p.given[0]}={p.given[1]}'])
        return steps+[p.equation,f'{p.variable}={p.answer}']
    if name=='NumberProblem':
        root=_equation(p.equation,'x')['root']
        return [p.equation,f'x={root}']+([str(p.answer)] if p.adjustment is not None else [])
    if name=='NumberComparison':
        root=_equation(p.equation,'x')['root']
        return [p.equation,f'x={root}']
    if name=='ConsecutiveSum':
        return [p.equation(0,'x'),f'x={p.numbers[0]}',', '.join(map(str,p.answer))]
    if name=='NumberPropertyProblem':
        code=p.type_code
        if code=='7101001':
            steps=[f'{n}의 약수는 '+','.join(map(str,sorted(_divisors(n)))) for n in p.values]
        elif code=='7101002':
            left='*'.join(str(n) for n in p.values)
            right='*'.join(f'({n})^{e}' for n,e in sorted(Counter(p.values).items()))
            return [f'{left}={right}']
        elif code=='7101005':
            steps=[f'{p.basis}={_prime_product(p.basis)}']
        elif code=='7101008':
            steps=[f'{p.basis}={_prime_product(p.basis) or 1}',
                   '홀수 지수의 소인수='+(','.join(map(str,p.odd_prime_factors)) or '없음')]
        else:
            return None
        return steps+[answer_text(p.answer)]
    if name=='CommonMultiplesProblem':
        if p.goal=='nearest':
            evidence='공배수후보='+','.join(map(str,p.candidate_multiples))
        else:
            evidence=f'공배수={p.basis}*n'
        return [evidence,answer_text(p.answer)]
    if name=='CoprimePractice':
        if p.base is None:
            selected=','.join(f'({a},{b})' for a,b in p.selected) or '없음'
        else:
            selected=','.join(map(str,p.selected)) or '없음'
        return ['서로소인'+('쌍=' if p.base is None else '수=')+selected,str(p.answer)]
    if name=='GcdLcmProduct':
        return [f'{p.operation}={p.answer}']
    if name=='SignedQuantity':
        sign='양수' if p.answer>0 else '음수'
        return [f'{p.direction}:{sign}',('+' if p.answer>0 else '')+str(p.answer)]
    if name=='RationalClass':
        proof=f'{p.literals[0]}:분모={p.values[0].denominator}'
        return [proof,str(len(p.selection)) if p.counting else answer_text(p.selection)]
    if name=='ExpressionModel':
        return [f'{k}={v}' for k,v in p.quantities]+[p.formula]
    if name=='PolynomialParts':
        terms=', '.join(_spelling({key:value}) for key,value in p.terms)
        proof=f'항={terms}' if p.goal!='항' else f'항의개수={len(p.terms)}'
        return [proof,p.answer_help]
    if name=='DegreeProblem':
        steps=[]
        for i,(terms,domain) in enumerate(p.entries):
            prefix='ㄱㄴㄷㄹㅁㅂㅅㅇ'[i]+':' if p.goal=='choice' else ''
            if domain:
                steps.append(prefix+'다항식이아니다')
            elif terms:
                key,value=max(terms,key=lambda pair:sum(e for _,e in pair[0]))
                steps.append(prefix+'최고차항='+_spelling({key:value}))
            else:
                steps.append(prefix+('차수없음' if p.goal=='choice' else '정리한식=0'))
        if p.goal=='choice':
            final=','.join(sorted(p.answer)) or '없음'
        else:
            final='차수없음' if p.answer is None else str(p.answer)
            if p.goal=='degree_and_linear':
                final+=',일차식' if p.answer==1 else ',일차식아님'
        return steps+[final]
    if name=='LikeTermsProblem' and p.reference is not None:
        lookup=dict(zip(p.terms,p.formulas))
        final=str(len(p.answer)) if p.count else ','.join(lookup[t] for t in sorted(p.answer))
        return ['문자부='+(_spelling({p.reference:Fraction(1)}) if p.reference else '상수'),final]
    if name=='EquationKind':
        from .core_207_text import _kind
        steps=[]
        for label,form in p.choices:
            kind,root=_kind(form)
            if kind=='방정식':
                steps.append((label+':' if p.goal else '')+f'{root[0]}={root[1]}')
            elif kind=='항등식':
                steps.append((label+':' if p.goal else '')+'0=0')
        return steps+[p.answer_help]
    if name=='CandidateSubstitution':
        steps=[]
        for candidate in p.candidates:
            a,b=p._sides(candidate)
            relation='=' if a==b else '<' if a<b else '>'
            steps.append(f'{p.variable}={candidate}: {a}{relation}{b}')
        return steps+[answer_text(p.answer)]
    if name=='LawIdentification':
        reasons={'교환':'곱하는 순서가 바뀌었어요','결합':'묶는 위치가 바뀌었어요','분배':'괄호 안의 각 항에 각각 곱해요'}
        return [f'({label}) {law}법칙, {reasons[law]}' for label,law in zip(p.labels,p.laws)]
    if name=='DistributedValue':
        return [f'a*(b{p.operation}c)=a*b{p.operation}a*c',
                f'a*b{p.operation}({p.ac})={p.difference}',f'a*b={p.value}']
    if name=='RoundTripSpeed':
        return [f'x/({p.outward_speed})+x/({p.return_speed})={p.time_hours}',
                f'x={p.one_way}',str(p.answer)]
    return None


def checked_solution(target,code):
    try:
        prepared=prepare_target(target)
        if prepared.learning_type_code!=code and not (
                prepared.analysis['status']=='linear_expression' and code in {'7103024','7103025','7103028','7103029','7103030'}):
            return None
        steps=solution(target)
        if not steps or len(steps)>100 or any(len(s)>2000 for s in steps):
            return None
        result=run_turn({'id':'adaptive-check','input_version_number':1,'subject':'mathematics',
                         'target_text':target,'source_text':target,'attempt_mode':'independent'}, {}, [],
                        {'intent':'submit','student_text':'','steps':[
                            {'id':str(i),'text':s,'state':'active'} for i,s in enumerate(steps)]},model_client=NoModel())
        check=result['response'].get('verification') or {}
        if (result['state']['solved'] and not result['state']['assisted'] and result['response']['tool_supported']
                and check.get('judgement')=='correct' and check.get('completion')=='complete'):
            return steps
    except (ValueError,ArithmeticError,TypeError,AttributeError,KeyError,IndexError):
        pass
    return None
