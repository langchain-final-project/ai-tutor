"""Build reviewed diagnostic paths. Run explicitly; never runs during API requests.

Question IDs/revisions pin this inventory. Canonical exceptions below are manual
annotations of the approved bank questions, not a general prose understanding
algorithm. Frozen profiles are validated against the existing exact generators.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.tutor import diagnostic as d, diagnostic_shapes as shapes, level_test_supply as supply
from app.tutor.unit_type_matcher import DEFAULT_BANK
from app.tutor.step_verifier import _equation


def checksum(value):
    import hashlib
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


EQUATIONS = {
 '42196':'(1/2)*x-2/3=-7/6', '42197':'(x+1)/2-(4*x+1)/3=5/4',
 '45918':'2*x-3=3*(x+1)', '45931':'(x+1)/2=1+(x-1)/3',
 '45942':'(2*x-1)/3+(3*x-2)/4=2', '45968':'-3*(x-1)+4=-2*(x-3)',
 '45969':'-3*(2*x-1)+2*x=-x-6', '62885':'2*(x-3)=5*x-9',
 '06162':'4*x-(x-10)=3*x-2*(x+6)'}


def build(bank):
    recipes, paths, questions = {}, {}, {}
    def graph(code):
        from app.tutor import adaptive_m1_foundations
        return (d.module_for(code) or adaptive_m1_foundations).load_graph()
    def common(code,label):
        node=graph(code)['types'][code]
        return {'type_code':code,'unit':[1,1,code[2:4]],'concept_ids':node['concept_ids'],
                'type_graph_sha256':checksum(node),'graph_sha256':checksum(graph(code)),
                'required_concept_ids':node['concept_ids'],'label':label}
    def adaptive(code,text,label):
        m=d.module_for(code);p=m.profile(text,code)
        if not p:raise ValueError('No verified seed: '+code+' '+text)
        r={**common(code,label),'kind':'adaptive','generator':m.__name__.rsplit('.',1)[-1],
           'generator_version':m.VERSION,'profile':p,'seed_text':p.get('template',text),
           'template_id':'DG-ADAPTIVE-'+code+'-'+checksum(p)[:12]}
        ident='profile:'+checksum(r)[:24];recipes[ident]=r;return ident
    def custom(code,spec,label):
        r={**common(code,label),'kind':'shape','generator':'diagnostic_shapes',
           'generator_version':shapes.VERSION,'spec':spec,
           'template_id':'DG-SHAPE-'+code+'-'+checksum(spec)[:12]}
        extras={'absolute_selection':['m1.s1.u02.c004'],
                'axis_parameter':['m1.s1.u03.c019'],
                'derived_pair':['m1.s1.u02.c009','m1.s1.u02.c012'],
                'selection_sum':['m1.s1.u02.c009','m1.s1.u02.c010'] if spec.get('rule')=='noninteger' else []}
        r['required_concept_ids']=sorted(set(r['concept_ids']+extras.get(spec['kind'],[])))
        ident='shape:'+checksum(r)[:24];recipes[ident]=r;return ident
    def peer(code,suffix,label):
        from app.tutor import adaptive_m1_foundations as f
        t=f.load_graph()['templates'][f'M1-{code}-{suffix:02d}']['source_text']
        return adaptive(code,t,label)
    for item in bank:
        code=item['type_code'];short=item['id'].split('_')[-1].split('.')[0]
        text=item['target_text'].replace('‒','-'); m=d.module_for(code)
        base_label='오답 문항과 같은 구조·수 표현'
        if code in ('7103048','7103050'):
            eq=EQUATIONS[short];fractional=_equation(eq,'x')['root'].denominator!=1
            base=custom(code,{'kind':'equation','equation':eq,'fractional_answer':fractional},base_label)
        elif code=='7101008':
            value={'60930':60,'61007':98,'61701':32,'63323':84,'02772':448}[short]
            base=custom(code,{'kind':'square_completion','value':value,
                'mode':'divide' if short=='02772' else 'equation' if short=='61701' else 'multiply'},base_label)
        elif code=='7102025':
            definitions={
                '45533':(['-6','5','4','5'],'+','-','-'),
                '45557':(['6','-1/2','-3','1/2'],'+','-','+'),
                '60325':(['2/3','-1/6','-4/9','1/3'],'-','+','+'),
                '62306':(['-3','-7','-5','3'],'+','+','+'),
                '62412':(['2','-4/3','3/2','-7/6'],'-','+','-')}
            values,a_op,b_op,goal=definitions[short]
            base=custom(code,{'kind':'defined_pair','values':values,'a_op':a_op,'b_op':b_op,'goal':goal},base_label)
        elif code in ('7101015','7101016'):
            parsed=m.read_problem(text);values=list(parsed.values)
            masks={'42256':[True,True,False],'42259':[True,False,False],
                   '42260':[True,True,True],'42252':[True]}
            spec={'kind':'common_divisors','values':values,'factored':masks.get(short,[False]*len(values)),
                  'given_gcd':code=='7101016' and len(values)==1,'mode':'count' if code=='7101016' else 'gcd'}
            base=custom(code,spec,base_label)
        elif code=='7101038':
            mode={'42326':'gcd','42328':'lcm','42330':'lcm'}[short]
            base=custom(code,{'kind':'product_relation','gcd':6 if short=='42326' else 8,'mode':mode,
                'cofactors':[1,5] if short=='42328' else [3,5],
                'source_product':{'42326':540,'42328':320,'42330':960}[short]},base_label)
        elif code=='7101031':
            base=custom(code,{'kind':'remainder','divisors':[5,6,8],'gap':1},base_label)
        elif code=='7102020':
            base=custom(code,{'kind':'absolute_selection','values':['-2.4','1/2','-4','-2','3']},base_label)
        elif code=='7102018' and short=='45552':
            base=custom(code,{'kind':'integer_range_sum','bounds':['-9/4','13/5']},base_label)
        elif code=='7104001':
            base=custom(code,{'kind':'midpoint','points':[-4,6],'mode':'center'},base_label)
        elif code in ('7102018','7102029','7102030'):
            from app.tutor.problem_target import prepare_target
            expression=prepare_target(text).analysis['normalized_text']
            base=custom(code,{'kind':'expression','expression':expression},base_label)
        else:
            canonical={'7104004':'x축 위에 있고 x좌표가 -7인 점의 좌표를 구하여라.',
                       '7104035':'반비례 상수: y=a/x의 그래프가 점 (2, -5)를 지난다. a를 구하여라.'}
            base=adaptive(code,canonical.get(code,text),base_label)
        extensions=[]
        if code=='7101001':
            extensions=[peer(code,3,'소수 판별 후 개수 세기'),
                custom(code,{'kind':'selection_sum','rule':'prime','values':[7,13,25,49,71,91,101,111]},'소수를 선택한 뒤 합 구하기'),
                custom(code,{'kind':'selection_sum','rule':'prime','values':[7,13,25,49,71,91,101,111],'largest':2},'소수 판별과 크기 조건을 함께 적용')]
        elif code=='7101008':
            extensions=[custom(code,{'kind':'square_bound','value':98,'lower':10},'제곱 조건에 두 자리 이상 조건 추가'),
                        custom(code,{'kind':'square_bound','value':84,'lower':100},'제곱 조건과 범위를 함께 적용')]
        elif code in ('7101015','7101016'):
            goal='gcd' if code=='7101015' else 'count'
            extensions=[custom(code,{'kind':'common_divisors','values':[48,360], 'mode':goal},'소인수분해부터 직접 적용'),
                        custom(code,{'kind':'common_divisors','values':[72,120,180], 'mode':goal},'세 수에 조건 적용')]
            if len(spec['values'])==3:
                extensions=[custom(code,{'kind':'common_divisors','values':spec['values'],'mode':goal},'세 수를 직접 소인수분해하여 적용'),
                            custom(code,{'kind':'common_divisors','values':[72,120,180,252],'mode':goal},'네 수의 공통 조건 함께 적용')]
        elif code=='7101017':
            extensions=[custom(code,{'kind':'coprime_range','reference':15,'interval':True,'mode':'count'},'구간에서 서로소인 수 판별'),
                        custom(code,{'kind':'coprime_range','reference':15,'interval':True,'mode':'sum'},'구간에서 서로소인 수를 골라 합 구하기')]
        elif code=='7101022':
            extensions=[custom(code,{'kind':'multiples_count','values':[12,18],'given':True},'하한과 상한이 있는 범위에 공배수 적용'),
                        custom(code,{'kind':'multiples_count','values':[12,18]},'최소공배수를 구한 뒤 범위 조건 적용')]
        elif code=='7101031':
            extensions=[custom(code,{'kind':'remainder','divisors':[5,6,8],'gap':2},'다른 공통 나머지 조건 적용'),
                        custom(code,{'kind':'remainder','divisors':[5,6,8],'gap':2,'lower':200},'나머지 조건에 하한 추가')]
        elif code=='7101038':
            extensions=[custom(code,{'kind':'product_relation','gcd':8,'mode':'other'},'한 수와 최대공약수·최소공배수로 다른 수 구하기'),
                        custom(code,{'kind':'product_relation','gcd':8,'mode':'sum'},'다른 수를 구한 뒤 두 수의 합 구하기')]
        elif code=='7102003':
            extensions=[peer(code,5,'분류할 수의 표현을 다양하게 적용'),
                custom(code,{'kind':'selection_sum','rule':'noninteger','values':['-9','7','-1.4','0.3','0','-25/5','-4.38','1/6']},'정수가 아닌 유리수를 골라 합 구하기')]
        elif code=='7102012':
            extensions=[custom(code,{'kind':'absolute_interval'},'절댓값에 하한과 상한을 함께 적용'),
                        custom(code,{'kind':'absolute_interval','fraction':True,'negative':True},'분수 경계와 음의 정수 조건 함께 적용')]
        elif code=='7102016':
            extensions=[custom(code,{'kind':'interval_count','bounds':['-11/3','2.9']},'분수·소수 경계와 등호 포함 여부 함께 적용'),
                        custom(code,{'kind':'interval_count','bounds':['-11/3','2.9'],'even':True},'경계 조건에 짝수 조건 추가')]
        elif code=='7102018':
            if short=='45552':
                extensions=[custom(code,{'kind':'integer_range_sum','bounds':['-13/3','17/4'],'mode':'negative'},'구간 조건에 음의 정수 선택 추가'),
                    custom(code,{'kind':'integer_range_sum','bounds':['-13/3','17/4'],'mode':'absolute_two'},'구간에서 절댓값으로 수를 골라 합 구하기')]
            else:
                extensions=[custom(code,{'kind':'expression','expression':'(+3)+((-7)+(-11))'},'괄호로 묶인 여러 정수의 덧셈'),
                    custom(code,{'kind':'integer_range_sum','bounds':['-9/4','13/5']},'구간에서 정수들을 찾아 합 구하기')]
        elif code=='7102020':
            extensions=[custom(code,{'kind':'absolute_selection','values':['-2.4','1/2','-4','-2','3'],'large':2},'절댓값이 큰 두 수와 작은 한 수의 합'),
                custom(code,{'kind':'absolute_selection','values':['-2.4','1/2','-4','-2','3','7/4'],'large':2,'small':2},'두 선택 조건을 함께 적용하여 합 구하기')]
        elif code=='7102025':
            extensions=[custom(code,{'kind':'defined_pair','values':['2','-4/3','3/2','-7/6'],
                'a_op':'-','b_op':'+','goal':'-','mode':'table'},'표의 분수 조건으로 두 수의 차 구하기'),
                custom(code,{'kind':'derived_pair','values':['2/3','-1/6','-4/9','1/3']},'두 수를 구한 결과로 새로운 수를 정의해 적용')]
        elif code=='7102026':
            extensions=[peer(code,6,'여러 분수와 빈칸의 관계 적용'),
                custom(code,{'kind':'equation','equation':'2/3-(x-5/4)=-7/6','fractional_answer':True,'blank':True},'괄호 안의 빈칸과 분수 관계 적용')]
        elif code=='7102027':
            extensions=[peer(code,5,'분수와 음수에서 연산 방향 바꾸기'),
                custom(code,{'kind':'wrong_twice','values':['-2/3','4/5','-1/2']},'두 연산을 잘못한 상황에서 바른 값 구하기')]
        elif code in ('7102029','7102030'):
            expr='(-1/2)+((+5/3)-(+3/4))-(-0.5)' if code=='7102029' else '2/5-(2/3+1/6)+0.3'
            extensions=[custom(code,{'kind':'expression','expression':expr},'괄호와 분수·소수를 함께 계산'),
                custom(code,{'kind':'expression','expression':'(-1/2)-((3/4)-(2/3+0.5))' if code=='7102029' else '3/5-(1/2-(2/3+0.4))'},'중첩 괄호를 순서대로 계산')]
        elif code in ('7103048','7103050'):
            forms=['-3*(2*x-1)+2*x=-x-6','4*x-(x-10)=3*x-2*(x+6)'] if code=='7103048' else ['(x+1)/2-(4*x+1)/3=5/4','(2*x-1)/3+(3*x-2)/4=(x+1)/2+1/6']
            if short in ('45969','06162','42197','45942'):
                forms[0]=forms[1]
                forms[1]='3*(2*x-1)-2*(x+4)=5*(x-2)+7' if code=='7103048' else '(2*x-1)/3-(3*x+2)/4=(x-3)/2+5/6'
            extensions=[custom(code,{'kind':'equation','equation':f,'fractional_answer':_equation(f,'x')['root'].denominator!=1},label)
                for f,label in zip(forms,['전개·항 정리 조건 확장','양변의 여러 항과 괄호 조건 함께 적용'])]
        elif code=='7104001':
            extensions=[custom(code,{'kind':'midpoint','points':[-4,6],'mode':'right'},'중점 조건으로 끝점의 좌표 구하기'),
                        custom(code,{'kind':'midpoint','points':[-4,6],'mode':'ends'},'중점과 전체 거리로 두 끝점 구하기')]
        elif code=='7104004':
            extensions=[custom(code,{'kind':'axis_parameter'},'축 위의 좌표 조건으로 미지수 구하기'),
                        custom(code,{'kind':'axis_parameter','mode':'both'},'두 축의 조건을 함께 사용하기')]
        elif code=='7104035':
            extensions=[custom(code,{'kind':'inverse_transfer','point':[2,-5]},'상수를 구한 뒤 다른 점의 함숫값 구하기'),
                        custom(code,{'kind':'inverse_transfer','point':[2,-5],'mode':'two'},'상수를 두 입력값에 적용해 합 구하기')]
        # Do not count the identical frozen profile as a form expansion.
        base_signature={k:v for k,v in recipes[base].items() if k not in ('label','template_id')}
        extensions=[r for r in extensions if {k:v for k,v in recipes[r].items() if k not in ('label','template_id')}!=base_signature]
        # Earlier support is optional, the actual source-matched baseline is mandatory.
        support=None
        if code in ('7103048','7103050'):
            f='2*(x+1)=8' if code=='7103048' else 'x/2+1=4'
            support=custom(code,{'kind':'equation','equation':f,'fractional_answer':False},'핵심 조건을 줄여 다시 확인')
        elif code=='7102020':support=peer(code,4,'수 선택 조건 없이 분수 덧셈 확인')
        elif code=='7102018' and short=='45552':support=peer(code,5,'구간 선택 없이 정수 덧셈 확인')
        if support:
            stage_ids=[support,base,*extensions];start=2
        else:
            stage_ids=[base,*extensions];start=1
        path_id='question:'+item['id']
        paths[path_id]={'type_code':code,'unit':list(item['unit']),'stages':stage_ids,
            'starting_level':start,'baseline_recipe':base,'review_basis':'matched_source_structure_numeric_representation_and_required_operations',
            'difficulty_claim':'relative_reviewed_progression_not_statistical_calibration'}
        questions[item['id']]={'question_version':item['version'],'path_id':path_id}
    return {'schema_version':'diagnostic-template-binding-v2','recipes':recipes,'paths':paths,
            'questions':questions,'bank_only':{}}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--write',action='store_true');args=parser.parse_args()
    document=build(supply.bank_candidates(DEFAULT_BANK))
    print('questions',len(document['questions']),'recipes',len(document['recipes']))
    if args.write:
        path=Path(__file__).resolve().parents[1]/'app/tutor/diagnostic_generation_bindings.json'
        path.write_text(json.dumps(document,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
