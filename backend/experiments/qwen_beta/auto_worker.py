# 학습 작업을 서비스 요청과 분리해 별도 프로세스에서 실행

import argparse
import gc
from pathlib import Path
import random
import sys
import traceback

from m1_shared_ocr import data, runtime, training
from .auto_policy import correction_mask, gate

sys.path.insert(0, str(data.ROOT / 'backend'))


def shared_hash(config):
    return config.get('shared_manifest_sha256', config['manifest_sha256'])


def release():
    import torch
    gc.collect(); torch.cuda.empty_cache(); torch.cuda.synchronize()


def evaluate(checkpoint, snapshot, options, run, phase, name='qwen'):
    model,processor,_=runtime.load_model(name,options,checkpoint,trainable=False)
    rows=[r for r in snapshot['rows'] if r['split']=='validation']
    references=data.labels_for(rows)
    result=runtime.evaluate(model,processor,rows,references,snapshot,name,options,run,phase)
    units={r['sample_id']:r['unit'] for r in rows}
    for row in result:
        row['unit']=units[row['sample_id']]
    del model,processor
    release()
    return result


def train_candidate(checkpoint,snapshot,snapshot_path,options,run,name='qwen'):
    import torch
    import torch.nn.functional as functional
    from peft import get_peft_model_state_dict
    model,processor,_=runtime.load_model(name,options,checkpoint,trainable=True)
    candidate=run/'candidate'; candidate.mkdir()
    rows=[r for r in snapshot['rows'] if r['split']=='train']
    random.Random(options['seed']).shuffle(rows)
    config={'model':name,'purpose':'train','created_at':data.now(),
        'manifest':data.relative(snapshot_path),'manifest_sha256':data.digest(snapshot_path),
        'shared_manifest_sha256':snapshot['shared_manifest_sha256'],
        'model_definition':runtime.MODELS[name],'local_model':runtime.local_model_info(name),
        'options':options,'training_order':[[1,r['sample_id']] for r in rows],
        'initialization':'continue current deployed adapter on corrected samples and verified replay',
        'resumed_from':str(checkpoint),'test_answers_loaded':False,
        'loss_scope':'Administrator full reviews: all four verified sections. Legacy student corrections: body only. Verified replay: full assistant response.'}
    data.write_new_json(candidate/'run_config.json',config)
    before={k:v.detach().cpu().clone() for k,v in get_peft_model_state_dict(model).items()}
    model.train(); model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant':False})
    model.get_base_model().model.visual.eval()
    parameters=[p for p in model.parameters() if p.requires_grad]
    optimizer=torch.optim.AdamW(parameters,lr=options['learning_rate'],weight_decay=0.0)
    history=[]
    for index,row in enumerate(rows,1):
        reference=data.resolve_asset(row['label']).read_text(encoding='utf-8')
        batch,prefix,image_tokens=runtime.batch_for(processor,row,snapshot['prompt'],name,options,
            reference=reference,image_token_id=model.config.image_token_id)
        target=batch['input_ids'][:,prefix:].clone()
        # 본문만 검수한 자료는 토큰 경계를 대조하고 나머지 구역을 손실 계산에서 제외
        if row['correction_only']:
            encoded=processor.tokenizer(reference,add_special_tokens=False,return_offsets_mapping=True)
            encoded_ids=torch.tensor(encoded['input_ids'],device=target.device)
            if len(encoded_ids)>target.shape[1] or not torch.equal(target[0,:len(encoded_ids)],encoded_ids):
                raise ValueError('수정 본문 토큰 경계가 맞지 않아 미검수 내용을 학습하지 않고 중단합니다.')
            mask=correction_mask(reference,encoded['offset_mapping'],target.shape[1])
            target[:,~torch.tensor(mask,device=target.device,dtype=torch.bool)]=-100
        optimizer.zero_grad(set_to_none=True)
        with torch.autocast('cuda',dtype=torch.bfloat16):
            output=model(**batch,use_cache=False,logits_to_keep=target.shape[1]+1)
            logits=output.logits[:,:-1]
            loss=functional.cross_entropy(logits.float().reshape(-1,logits.shape[-1]),target.reshape(-1),ignore_index=-100)
        if not torch.isfinite(loss):
            raise RuntimeError('추가 학습 손실이 유한하지 않습니다.')
        loss.backward()
        norm=torch.nn.utils.clip_grad_norm_(parameters,1.0,error_if_nonfinite=True)
        if norm.item()<=0:
            raise RuntimeError('추가 학습의 기울기가 없습니다.')
        optimizer.step()
        record={'step':index,'sample_id':row['sample_id'],'loss':loss.item(),'grad_norm':norm.item(),'image_tokens':image_tokens}
        history.append(record); runtime.log(record)
        del batch,target,output,logits,loss
    actual=get_peft_model_state_dict(model)
    if all(torch.equal(value,actual[key].detach().cpu()) for key,value in before.items()):
        raise RuntimeError('추가 학습 후 어댑터가 갱신되지 않았습니다.')
    path=training.save_checkpoint(candidate,model,processor,optimizer,config,history,len(rows))
    runtime.write_result(candidate/'history.json',history)
    return path


def main(argv=None):
    parser=argparse.ArgumentParser(description="현재 Qwen 어댑터 평가 후 추가 학습과 후보 평가 실행")
    parser.add_argument('--snapshot',required=True,type=Path)
    parser.add_argument('--checkpoint',required=True,type=Path)
    parser.add_argument('--model',choices=('qwen','omniedu'),default='qwen')
    args=parser.parse_args(argv)
    run=args.snapshot.resolve().parent
    try:
        snapshot=data.read_json(args.snapshot)
        if snapshot['schema_version']!='ocr-auto-snapshot-v1' or snapshot.get('test_answers_loaded') is not False:
            raise ValueError('자동 학습 스냅샷 형식이 다릅니다.')
        parent=data.read_json(args.checkpoint.parent/'run_config.json')
        training.checkpoint_info(args.checkpoint,args.model,parent['manifest_sha256'],require_training=True)
        if shared_hash(parent)!=snapshot['shared_manifest_sha256'] or snapshot['prompt']!=data.PROMPT:
            raise ValueError('기존 모델과 공통 분할·지시문이 다릅니다.')
        # 학습 직전에 자료 분할과 파일 해시를 다시 검사해 평가 자료 혼입 방지
        for row in snapshot['rows']:
            if row['split'] not in {'train','validation'}:
                raise ValueError('최종 시험 자료를 자동 학습·모델 선택에 사용할 수 없습니다.')
            for kind in ['image','label']:
                if data.digest(data.resolve_asset(row[kind]))!=row[kind+'_sha256']:
                    raise ValueError('스냅샷 파일이 변경됐습니다.')
        options=dict(parent['options'])
        options.update(epochs=1,learning_rate=0.00001,batch_size=1)
        before=evaluate(args.checkpoint,snapshot,options,run,'active_validation',args.model)
        candidate=train_candidate(args.checkpoint,snapshot,args.snapshot,options,run,args.model)
        release()
        runtime.write_result(run/'candidate_ready.json',{'checkpoint':data.relative(candidate)})
        after=evaluate(candidate,snapshot,options,run,'candidate_validation',args.model)
        decision=gate(before,after,full_review=bool(snapshot.get('full_review')))
        runtime.write_result(run/'worker_result.json',{'status':'completed','checkpoint':data.relative(candidate),
            'decision':decision,'training_executed':True,'test_executed':False})
    except BaseException as error:
        runtime.write_result(run/'worker_failure.json',{'error':repr(error),'traceback':traceback.format_exc()})
        raise


if __name__=='__main__':
    main()
