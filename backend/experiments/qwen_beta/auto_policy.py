# GPU 없이 검사 가능한 추가 학습 어댑터의 자동 교체 기준

import re

HEADINGS = ('[본문과 선택지]','[표]','[그림에 표시된 정보]','[판독 불가]')


def body(text):
    pattern=r'(?m)^[ \t]*('+ '|'.join(re.escape(h) for h in HEADINGS)+r')[ \t]*\r?$'
    matches=list(re.finditer(pattern,text))
    valid=tuple(m[1] for m in matches)==HEADINGS and not text[:matches[0].start()].strip() if matches else False
    if valid:
        parts=[text[m.end():matches[i+1].start() if i+1<len(matches) else len(text)].strip() for i,m in enumerate(matches)]
        return parts[0],all(parts)
    return text.strip(),False


def gate(before, after, *, minimum_cer_gain=0.002, minimum_samples=12, full_review=False):
    from m1_shared_ocr.runtime import edit_distance
    from app.tutor.unit_type_matcher import canonical
    if len(before)<minimum_samples or [r['sample_id'] for r in before]!=[r['sample_id'] for r in after]:
        return {'promote':False,'reasons':['검증 문제 수 또는 전후 평가 목록이 맞지 않습니다.']}
    totals={key:{'errors':0,'characters':0,'korean_errors':0,'critical_errors':0,'seconds':0,'units':{}} for key in ('active','candidate')}
    reasons=[]
    for old,new in zip(before,after):
        if old['reference']!=new['reference']:
            return {'promote':False,'reasons':['전후 평가 정답이 다릅니다.']}
        ref=old['reference'] if full_review else body(old['reference'])[0]
        reference=canonical(ref).replace('×','*').replace('÷','/')
        expected=re.findall(r'\\[a-zA-Z]+|\d+(?:\.\d+)?|[a-zA-Z]|[+\-*/=<>≤≥^{}()|]',reference)
        critical=[]
        for phase,record in [('active',old),('candidate',new)]:
            parsed,valid=body(record['text'])
            predicted=record['text'] if full_review else parsed
            value=canonical(predicted).replace('×','*').replace('÷','/')
            errors=edit_distance(reference,value)
            math=edit_distance(expected,re.findall(r'\\[a-zA-Z]+|\d+(?:\.\d+)?|[a-zA-Z]|[+\-*/=<>≤≥^{}()|]',value))
            critical.append(math)
            total=totals[phase]
            total['errors']+=errors
            total['characters']+=len(reference)
            total['critical_errors']+=math
            total['korean_errors']+=edit_distance(re.findall('[가-힣]',reference),re.findall('[가-힣]',value))
            total['seconds']+=record.get('seconds',0)
            unit=record.get('unit',record['sample_id'].split('_')[1] if '_' in record['sample_id'] else 'all')
            bucket=total['units'].setdefault(unit,[0,0])
            bucket[0]+=errors; bucket[1]+=len(reference)
            if phase=='candidate' and (not valid or not record.get('finished') or record.get('deadline_hit')):
                reasons.append('새 모델의 출력 형식·종료 상태가 불완전합니다.')
        # 전체 문자 오류율이 개선돼도 한 문항의 수식 오류가 늘면 교체 보류
        if critical[1]>critical[0]:
            reasons.append('숫자·부호·수식 토큰 오류가 늘어난 검증 문제가 있습니다.')
    for total in totals.values():
        total['cer']=total['errors']/max(1,total['characters'])
    old,new=totals['active'],totals['candidate']
    if old['cer']-new['cer']<minimum_cer_gain:
        reasons.append('문자 오류율의 개선 폭이 기준보다 작거나 성능이 떨어졌습니다.')
    if new['korean_errors']>old['korean_errors']:
        reasons.append('한글 오류가 증가했습니다.')
    if any(new['units'][u][0]>values[0] for u,values in old['units'].items()):
        reasons.append('성능이 떨어진 단원이 있습니다.')
    if new['seconds']>old['seconds']*1.5+30:
        reasons.append('생성 시간이 허용 범위보다 늘었습니다.')
    return {'promote':not reasons,'reasons':list(dict.fromkeys(reasons)), 'summary':totals,
            'minimum_cer_gain':minimum_cer_gain,'validation_count':len(before),
            'scope':'고정 검증용 본문 OCR 지표의 판정이며 모든 사진의 개선이나 수학적 동치를 보장하지 않습니다.'}


def correction_mask(reference, offsets, total_length):
    # 본문만 검수한 경우 표 제목 앞에서 끝나는 토큰만 학습에 사용
    boundary=reference.index('[표]')
    if len(offsets)>total_length:
        raise ValueError('정답 토큰 경계가 맞지 않습니다.')
    mask=[False]*total_length
    for i,(start,end) in enumerate(offsets):
        mask[i]=start<end and end<=boundary
    if not any(mask):
        raise ValueError('학습할 본문 토큰이 없습니다.')
    return mask
