"""유휴 GPU에서 후보를 학습·평가하고 검증된 어댑터만 적용하는 로컬 제어기."""

from contextlib import contextmanager
import gc
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import uuid

from m1_shared_ocr import data, runtime, training

sys.path.insert(0,str(data.ROOT/'backend'))
from app.db.submissions import submission_connection
from app.db import ocr_training_reviews as reviews
from app.db import ocr_auto_training as jobs
from app.ocr.images import open_image
from app.ocr.selection import crop_photo_region
from app.tutor.unit_type_matcher import template
from .auto_policy import body

AUTO_ROOT=data.ROOT/'.venv/ocr-auto-training'
ACTIVE_POINTER=AUTO_ROOT/'active-qwen.json'


def shared_hash(config):
    return config.get('shared_manifest_sha256',config['manifest_sha256'])


def read_active_pointer(path=ACTIVE_POINTER):
    path=Path(path)
    if not path.is_file():
        return None
    value=data.read_json(path)
    checkpoint=data.resolve_asset(value['checkpoint'])
    config=data.read_json(checkpoint.parent/'run_config.json')
    info,_=training.checkpoint_info(checkpoint,'qwen',config['manifest_sha256'],require_training=True)
    if info['adapter_sha256']!=value['adapter_sha256'] or not value.get('gate_passed'):
        raise ValueError('자동 적용 모델의 검증 정보가 맞지 않습니다.')
    return checkpoint


def batch_fingerprint(groups):
    rows=sorted((r['review_id'],r['body_sha256'],r['image_context_sha256']) for group in groups for r in group)
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def selection_current(connection, review_ids, manifest):
    active={r['review_id'] for g in reviews.collected_groups(connection,manifest=manifest) for r in g}
    return set(review_ids).issubset(active)


def build_snapshot(connection, selected, manifest_path, active_checkpoint, run):
    """정답·이미지 사본을 고정한다. test/excluded 정답을 평가 입력으로 읽지 않는다."""
    manifest_path=Path(manifest_path).resolve()
    manifest=data.read_json(manifest_path)
    parent=data.read_json(Path(active_checkpoint).parent/'run_config.json')
    if data.digest(manifest_path)!=shared_hash(parent) or manifest['prompt']!=data.PROMPT:
        raise ValueError('현재 모델과 공통 분할·지시문이 다릅니다. 자동 학습을 보류합니다.')
    validation=[r for r in manifest['samples'] if r['split']=='validation']
    if len(validation)<12 or len({r['group_id'] for r in validation})<6:
        raise ValueError('학습과 분리된 검증 문항 12개 이상이 필요합니다.')
    split_by_group={}
    for row in manifest['samples']:
        previous=split_by_group.setdefault(row['group_id'],row['split'])
        if previous!=row['split']:
            raise ValueError('문제 그룹이 학습과 평가에 섞여 있습니다.')
    run=Path(run)
    run.mkdir(parents=True,exist_ok=False)
    (run/'images').mkdir()
    (run/'labels').mkdir()
    rows=[]

    def add(sid,image_bytes,reference,split,unit,group,correction=False):
        image_path=run/'images'/(sid+'.png')
        image_path.write_bytes(image_bytes)
        label=run/'labels'/(sid+'.txt')
        label.write_text(reference,encoding='utf-8')
        rows.append({'sample_id':sid,'image':data.relative(image_path),'image_sha256':data.digest(image_path),
            'label':data.relative(label),'label_sha256':data.digest(label),'split':split,'unit':unit,
            'group_id':group,'correction_only':correction})

    all_groups=reviews.collected_groups(connection,manifest=manifest_path,include_used=True)
    existing_groups={r['problem_group_key'] for g in all_groups for r in g}
    selected_ids={r['review_id'] for g in selected for r in g}
    # 최근에 학습한 사용자 수정본도 복습한다. 신규 수량 집계와는 별개다.
    prior=[g for g in all_groups if not any(r['review_id'] in selected_ids for r in g)][-20:]
    for index,group in enumerate(selected+prior):
        item=max(group,key=lambda r:r['input_version_id'])
        if split_by_group.get(item['problem_group_key'],'train')!='train':
            raise ValueError('수정 자료가 평가용 그룹에 속합니다.')
        photo=connection.execute('''SELECT p.image_content FROM uploaded_problems p
            JOIN problem_submissions s ON s.uploaded_problem_id=p.id WHERE s.id=?''',(item['submission_id'],)).fetchone()[0]
        if hashlib.sha256(photo).hexdigest()!=item['image_sha256']:
            raise ValueError('수정 자료의 원본 사진 해시가 다릅니다.')
        raw=json.loads(item['raw_response_json'])
        if raw.get('selected_region'):
            photo=crop_photo_region(photo,raw['selected_region'])
        with open_image(photo) as image:
            rotation=raw.get('rotation_ccw',0)
            if rotation not in {0,90,180,270}:
                raise ValueError('사진 회전 정보가 올바르지 않습니다.')
            corrected=image.rotate(rotation,expand=True)
            with corrected,io.BytesIO() as output:
                corrected.save(output,format='PNG')
                image_bytes=output.getvalue()
        reference='[본문과 선택지]\n'+item['content_text']+'\n\n[표]\n없음\n\n[그림에 표시된 정보]\n없음\n\n[판독 불가]\n없음'
        # 아래 세 항목은 미검수 자리 표시자이며 학습 손실에서 완전히 제외한다.
        add(f'correction-{item["input_version_id"]}',image_bytes,reference,'train','correction',item['problem_group_key'],True)
    source_checks=[]
    for row in manifest['samples']:
        if row['split'] not in {'train','validation'}:
            continue
        if row['split']=='train' and row['group_id'] in existing_groups:
            continue  # 수정된 원본문제에 과거 정답을 다시 가르치지 않는다.
        image=data.resolve_asset(row['image']); label=data.resolve_asset(row['label'])
        for path,expected in ((image,row['image_sha256']),(label,row['label_sha256'])):
            if data.digest(path)!=expected:
                raise ValueError('기존 검수 자료가 manifest와 다릅니다: '+row['sample_id'])
            source_checks.append({'path':data.relative(path),'sha256':expected})
        reference=label.read_text(encoding='utf-8-sig').strip()
        if not body(reference)[1]:
            raise ValueError('기존 검수 정답의 네 항목 형식을 확인해 주세요: '+row['sample_id'])
        add(('validation-' if row['split']=='validation' else 'replay-')+row['sample_id'],image.read_bytes(),reference,
            row['split'],row['unit'],row['group_id'])
    train_groups={r['group_id'] for r in rows if r['split']=='train'}
    if train_groups & {r['group_id'] for r in rows if r['split']=='validation'}:
        raise ValueError('학습과 검증 그룹이 겹칩니다.')
    document={'schema_version':'ocr-auto-snapshot-v1','prompt':manifest['prompt'],
        'shared_manifest_sha256':data.digest(manifest_path),'rows':rows,'source_checks':source_checks,
        'review_ids':sorted(selected_ids),'new_problem_groups':len(selected),'test_answers_loaded':False}
    data.write_new_json(run/'snapshot.json',document)
    return document


@contextmanager
def controller_lock(path):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    file=path.open('a+b')
    try:
        if path.stat().st_size==0:
            file.write(b'0'); file.flush()
        file.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(file.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        file.close()


class AutoTrainer:
    def __init__(self,inference,database,manifest,*,idle_seconds=120,timeout=3600):
        self.inference=inference; self.database=Path(database).resolve(); self.manifest=Path(manifest).resolve()
        self.idle_seconds=idle_seconds; self.timeout=timeout
        self.stop_event=threading.Event(); self.blocked_batch=None
        self.thread=threading.Thread(target=self.run,name='ocr-auto-training',daemon=True)

    def update(self,phase,message,enabled=True):
        with submission_connection(self.database,immediate=True) as c:
            jobs.state(c,phase,message,enabled=enabled)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set(); self.thread.join(timeout=15)

    def run(self):
        try:
            with controller_lock(AUTO_ROOT/'controller.lock'):
                with submission_connection(self.database,immediate=True) as c:
                    reviews.ensure_training_review_schema(c); jobs.ensure_schema(c)
                    pointer=data.read_json(ACTIVE_POINTER) if ACTIVE_POINTER.exists() else {}
                    for rid, in c.execute("SELECT id FROM ocr_auto_training_runs WHERE status='running'").fetchall():
                        if pointer.get('run_id')==rid:
                            jobs.finish_run(c,rid,'promoted',candidate=data.resolve_asset(pointer['checkpoint']),decision={'promote':True,'recovered':True})
                        else:
                            jobs.finish_run(c,rid,'failed',error='이전 실행이 중단됐습니다. 기존 모델을 유지합니다.')
                while not self.stop_event.is_set():
                    try:
                        self.tick()
                    except Exception as error:
                        print('AUTO_TRAIN_BLOCKED',type(error).__name__,str(error),flush=True)
                        self.update('blocked','자동 학습 설정·분할·원본 자료를 확인해 주세요. 기존 모델을 사용합니다.')
                    self.stop_event.wait(30)
                self.update('disabled','자동 학습 서버가 종료되었습니다.',False)
        except Exception as error:
            print('AUTO_TRAIN_CONTROLLER_STOPPED',type(error).__name__,str(error),flush=True)

    def tick(self):
        with submission_connection(self.database,immediate=True) as c:
            threshold=c.execute('SELECT threshold FROM ocr_auto_training_controller WHERE id=1').fetchone()[0]
            reviews.collect_existing_confirmed(c,threshold=threshold,manifest=self.manifest)
            groups=reviews.collected_groups(c,manifest=self.manifest)
            if len(groups)<threshold:
                self.update_later=('collecting',f'수정·확인 완료한 새 문제를 모으고 있습니다: {len(groups)}/{threshold}')
            else:
                self.update_later=None
        if self.update_later:
            self.update(*self.update_later); return
        if not 1<=threshold<=100:
            raise ValueError('자동 학습의 신규 문제 기준은 1~100 범위에서 설정하세요.')
        selected=groups[:max(32,threshold)]
        fingerprint=batch_fingerprint(selected)
        with submission_connection(self.database) as c:
            blocked=jobs.run_block_reason(c,fingerprint)
        if blocked:
            self.update('cooldown',blocked); return
        if self.blocked_batch==fingerprint:
            self.update('blocked','자료·설정을 수정한 뒤 모델 서버를 재시작해 주세요. 기존 모델을 유지합니다.'); return
        inference=self.inference
        if time.monotonic()-inference.last_request_at<self.idle_seconds or not inference.lock.acquire(blocking=False):
            self.update('waiting_idle','OCR 요청이 끝나고 GPU가 유휴 상태가 되기를 기다립니다.'); return
        try:
            self.execute(selected,fingerprint,threshold)
        finally:
            inference.last_request_at=time.monotonic()
            inference.maintenance=False
            inference.lock.release()

    def execute(self,selected,fingerprint,threshold):
        inference=self.inference
        old_checkpoint=inference.checkpoints['qwen']; old_config=inference.configs['qwen']
        run_id=uuid.uuid4().hex
        run=AUTO_ROOT/'runs'/run_id
        try:
            with submission_connection(self.database) as c:
                snapshot=build_snapshot(c,selected,self.manifest,old_checkpoint,run)
        except Exception:
            self.blocked_batch=fingerprint
            raise
        with submission_connection(self.database,immediate=True) as c:
            reason=jobs.start_run(c,run_id,old_checkpoint,run,snapshot['review_ids'],fingerprint)
        if reason:
            self.update('cooldown',reason); return
        inference.maintenance=True
        self.update('training','추가 학습과 전후 평가 중입니다. OCR은 잠시 사용할 수 없습니다.')
        inference.unload_for_training()
        pointer_before=ACTIVE_POINTER.read_bytes() if ACTIVE_POINTER.exists() else None
        promoted=False
        try:
            command=[sys.executable,'-B','-X','utf8','-u',str(data.ROOT/'backend/experiments/run_ocr_auto_training.py'),
                     '--snapshot',str(run/'snapshot.json'),'--checkpoint',str(old_checkpoint)]
            flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
            with (run/'worker.log').open('w',encoding='utf-8') as log:
                process=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,creationflags=flags,cwd=data.ROOT)
                started=time.monotonic()
                while process.poll() is None:
                    if self.stop_event.wait(3) or time.monotonic()-started>self.timeout:
                        process.terminate()
                        try: process.wait(timeout=10)
                        except subprocess.TimeoutExpired: process.kill(); process.wait()
                        raise RuntimeError('자동 학습이 중단되거나 실행 시간을 초과했습니다.')
                    phase='evaluating' if (run/'candidate_ready.json').exists() else 'training'
                    self.update(phase,'추가 학습 모델을 기존 모델과 비교하고 있습니다. OCR은 잠시 사용할 수 없습니다.')
            if process.returncode!=0:
                raise RuntimeError('자동 학습·검증 프로세스가 실패했습니다.')
            result=data.read_json(run/'worker_result.json')
            decision=result['decision']; candidate=data.resolve_asset(result['checkpoint'])
            with submission_connection(self.database) as c:
                if not selection_current(c,snapshot['review_ids'],self.manifest):
                    decision={'promote':False,'reasons':['실행 중 수정 자료가 변경되어 적용하지 않습니다.']}
            if any(data.digest(data.resolve_asset(item['path']))!=item['sha256'] for item in snapshot['source_checks']):
                decision={'promote':False,'reasons':['실행 중 검수·검증 자료가 변경되어 적용하지 않습니다.']}
            if decision['promote']:
                config=data.read_json(candidate.parent/'run_config.json')
                info,_=training.checkpoint_info(candidate,'qwen',config['manifest_sha256'],require_training=True)
                inference.checkpoints['qwen']=candidate; inference.configs['qwen']=config
                inference.activate('qwen')  # 실제 서비스 환경의 로딩 성공 후에만 활성 포인터를 쓴다.
                runtime.write_result(ACTIVE_POINTER,{'schema_version':'ocr-active-adapter-v1','run_id':run_id,
                    'checkpoint':data.relative(candidate),'previous_checkpoint':data.relative(old_checkpoint),
                    'adapter_sha256':info['adapter_sha256'],'gate_passed':True})
                promoted=True
            else:
                inference.activate('qwen')
            with submission_connection(self.database,immediate=True) as c:
                jobs.finish_run(c,run_id,'promoted' if promoted else 'rejected',candidate=candidate,decision=decision)
            inference.checkpoint=inference.checkpoints['qwen']
            inference.identity.update(checkpoint=str(inference.checkpoint),adapter_sha256=data.digest(inference.checkpoint/'adapter_model.safetensors'))
            runtime.write_result(run/'deployment.json',{'promoted':promoted,'active_checkpoint':str(inference.checkpoint),'decision':decision})
            self.update('promoted' if promoted else 'rejected','검증을 통과해 새 모델을 적용했습니다.' if promoted else '개선 기준을 통과하지 못해 기존 모델을 유지합니다.')
        except Exception as error:
            print('AUTO_TRAIN_FAILED',type(error).__name__,str(error),flush=True)
            inference.checkpoints['qwen']=old_checkpoint; inference.configs['qwen']=old_config
            inference.unload_for_training()
            if pointer_before is None:
                if ACTIVE_POINTER.exists(): ACTIVE_POINTER.unlink()
            else:
                temporary=ACTIVE_POINTER.with_suffix('.restore.tmp'); temporary.write_bytes(pointer_before); temporary.replace(ACTIVE_POINTER)
            try:
                inference.activate('qwen')
            finally:
                with submission_connection(self.database,immediate=True) as c:
                    jobs.finish_run(c,run_id,'failed',error='학습·평가·새 모델 적용에 실패해 기존 모델을 유지합니다.')
                self.update('failed','추가 학습에 실패해 기존 모델을 유지합니다. 로컬 실행 로그를 확인해 주세요.')
