import { ApiError } from './auth';
import { MathText } from './MathText';
import { useDiagnostic, type DiagnosticTransport } from './diagnostic-client';
import './diagnostic-learning.css';
const transport: DiagnosticTransport = {
  async get<T>(path: string): Promise<T> { return request(path); },
  async post<T>(path: string, body: unknown): Promise<T> { return request(path, body); },
};
async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {credentials:'same-origin',
    ...(body !== undefined ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {})});
  const value = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, value?.detail);
  return value as T;
}
export function DiagnosticLearning() {
  const flow = useDiagnostic(transport); const s = flow.active;
  return <section className="diagnostic-learning" aria-busy={flow.busy}>
    <h2>진단평가 보충 학습</h2>
    <p>진단평가에서 틀린 유형을 새 문제로 연습해요. 유형별로 3문제를 연속으로 맞히면 보충 학습이 끝나요.</p>
    {flow.error && <p role="alert" className="diagnostic-error">{flow.error}</p>}
    <button type="button" disabled={flow.busy} onClick={() => void flow.refresh()}>기록 새로고침</button>
    {!s ? <div className="diagnostic-list">
      {!flow.busy && !flow.error && !flow.records.length && <p>진단평가를 마치면 보충할 유형이 여기에 나타나요.</p>}
      {flow.records.map(record => <button key={record.id} disabled={flow.busy} onClick={() => flow.select(record)}>
        중{record.grade}-{record.semester} · {record.phase === 'completed' ? '보충 완료' : record.phase === 'unsupported' ? '지원 문항 확인 필요' : '이어서 보충하기'}
        <span>{record.types.filter(t => t.completed).length}/{record.types.length}개 유형 완료</span>
      </button>)}
    </div> : <>
      <button type="button" disabled={flow.busy} onClick={() => flow.select(null)}>목록으로</button>
      <h3>중{ s.grade }-{ s.semester } 보충 학습</h3>
      <ul className="diagnostic-types">{s.types.map(t => <li key={t.code}>
        <strong>{t.name}</strong><span>{t.completed ? '보충 완료' : `목표 수준 ${t.level} · 연속 정답 ${t.streak}/3`}</span>
      </li>)}</ul>
      {!!s.coverage.unsupported_types.length && <p role="status">일부 오답 유형은 현재 자동 채점 문항이 없어 보류 중이에요. 지원되는 유형의 완료와 구분해요.</p>}
      {s.last_result && <p role="status">{s.last_result.correct ? '정답이에요.' : '틀렸어요. 다음 문제에서 다시 연습해요.'} {s.last_result.type_completed ? '이 유형의 보충 학습을 마쳤어요!' : `연속 정답 ${s.last_result.streak}/3`}</p>}
      {s.phase === 'completed' ? <p>지원되는 유형의 보충 학습을 모두 마쳤어요.</p> : s.current ? <form key={s.current.id} onSubmit={event => {event.preventDefault(); void flow.submit();}} className="diagnostic-card">
        <h3>{s.current.type_name}</h3>
        <p>{s.current.diagnostic_difficulty?.effective_level == null ? '같은 유형의 새 문제 · 난이도 등급 미확정' : `연습 수준 ${s.current.diagnostic_difficulty.effective_level}`}</p>
        <div className="diagnostic-question"><MathText text={s.current.question_text}/></div>
        {s.current.geometry_image && <img className="diagnostic-image" src={`/api/diagnostics/${s.id}/image`} alt="이번 문제의 원본 그림"/>}
        <label>답<input autoComplete="off" value={flow.answer} disabled={flow.busy || flow.retrying} onChange={e => flow.setAnswer(e.target.value)} maxLength={1000}/></label>
        <button type="submit" disabled={flow.busy || !flow.answer.trim()}>{flow.retrying ? '같은 답 다시 전송' : '답 제출'}</button>
      </form> : s.phase === 'remediation' ? <>
        {s.blocked_reason && <p role="status">{s.blocked_reason}</p>}
        <button type="button" disabled={flow.busy} onClick={() => void flow.next()}>{s.blocked_reason ? '새 문항 다시 확인' : '다음 문제 풀기'}</button>
      </> : null}
    </>}
  </section>;
}
