# 자동 학습 실행 기록과 일일 제한 관리. GPU 작업은 별도 실행

import json
from pathlib import Path
import time


def ensure_schema(connection, threshold=None):
    path=Path(__file__).resolve().parents[2]/'migrations/012_ocr_auto_training.sqlite.sql'
    for statement in path.read_text(encoding='utf-8').split(';'):
        if statement.strip():
            connection.execute(statement)
    if threshold is not None:
        connection.execute('UPDATE ocr_auto_training_controller SET threshold=? WHERE id=1',(threshold,))


def state(connection, phase, message, *, enabled=True, now=None):
    connection.execute('UPDATE ocr_auto_training_controller SET enabled=?,phase=?,message=?,heartbeat_epoch=? WHERE id=1',
                       (int(enabled),phase,message,time.time() if now is None else now))


def summary(connection, *, now=None):
    if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='ocr_auto_training_controller'").fetchone():
        return {'enabled':False,'phase':'disabled','message':'자동 학습 서버가 활성화되지 않았습니다.'}
    row=connection.execute('SELECT enabled,phase,message,heartbeat_epoch,threshold FROM ocr_auto_training_controller WHERE id=1').fetchone()
    live=bool(row and row[0] and (time.time() if now is None else now)-row[3]<180)
    result={'enabled':live,'phase':row[1] if live else 'disabled','message':row[2] if live else '자동 학습 서버를 실행해 주세요.',
            'threshold':row[4] if row else 10}
    latest=connection.execute('SELECT id,status,decision_json,error_message FROM ocr_auto_training_runs ORDER BY started_epoch DESC LIMIT 1').fetchone()
    if latest:
        decision=json.loads(latest[2]) if latest[2] else None
        result['last_run']={'id':latest[0],'status':latest[1], 'decision':decision, 'error':latest[3]}
    return result


def run_block_reason(connection, batch_hash, *, now=None):
    now=time.time() if now is None else now
    latest=connection.execute('SELECT started_epoch,status,batch_sha256 FROM ocr_auto_training_runs ORDER BY started_epoch DESC LIMIT 1').fetchone()
    if latest:
        # 24시간 내 중복 실행과 같은 자료로 실패한 학습의 반복 실행 차단
        if now-latest[0]<24*60*60:
            return '하루 최대 1회 제한으로 다음 실행을 기다립니다.'
        if latest[1]=='failed' and latest[2]==batch_hash:
            return '같은 자료의 실패 원인을 확인해야 합니다. 새 자료가 모이면 다시 시도합니다.'
    return None


def start_run(connection, run_id, checkpoint, directory, review_ids, batch_hash, *, now=None):
    now=time.time() if now is None else now
    reason=run_block_reason(connection,batch_hash,now=now)
    if reason:
        return reason
    connection.execute('INSERT INTO ocr_auto_training_runs(id,started_epoch,status,previous_checkpoint,work_directory,review_ids_json,batch_sha256) VALUES(?,?,\'running\',?,?,?,?)',
                       (run_id,now,str(checkpoint),str(directory),json.dumps(review_ids),batch_hash))
    return None


def finish_run(connection, run_id, status, *, candidate=None, decision=None, error=None, now=None):
    now=time.time() if now is None else now
    connection.execute('UPDATE ocr_auto_training_runs SET status=?,candidate_checkpoint=?,decision_json=?,error_message=?,finished_epoch=? WHERE id=?',
        (status,str(candidate) if candidate else None,json.dumps(decision,ensure_ascii=False) if decision else None,error,now,run_id))
    if status in {'promoted','rejected'}:
        row=connection.execute('SELECT review_ids_json FROM ocr_auto_training_runs WHERE id=?',(run_id,)).fetchone()
        for rid in json.loads(row[0]):
            connection.execute("UPDATE ocr_training_reviews SET used_in_training_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",(rid,))
