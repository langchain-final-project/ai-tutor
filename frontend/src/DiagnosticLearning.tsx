import { exhaustedPractice, practiceDifficulty, practiceUnavailable, unsupportedPractice } from './level-remediation';
import { ApiError } from './auth';
import { MathText } from './MathText';
import { useDiagnostic, type DiagnosticTransport } from './diagnostic-client';
import { levelTestRoundHref, type readLevelTestPractice } from './level-test-api';
import './diagnostic-learning.css';
const transport: DiagnosticTransport = {
  async get<T>(path: string): Promise<T> { return request(path); },
  async post<T>(path: string, body: unknown): Promise<T> { return request(path, body); },
};
async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {credentials:'same-origin', cache:'no-store',
    ...(body !== undefined ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {})});
  const value = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, value?.detail);
  return value as T;
}
export function DiagnosticLearning({ entry }: { entry?: ReturnType<typeof readLevelTestPractice> }) {
  const flow = useDiagnostic(transport, entry?.assessmentId, entry?.conceptId, entry?.typeCode);
  const s = flow.active;
  const selected = s?.remediation?.concepts.find(concept => concept.concept_id === entry?.conceptId);
  const selectedType = s?.types.find(type => type.code === entry?.typeCode);
  const wrongType = Boolean(entry?.typeCode && s?.current && s.current.type_code !== entry.typeCode);
  const linked = Boolean(entry?.assessmentId);
  const unavailable = practiceUnavailable(s?.remediation, s?.blocked_reason, entry?.conceptId, entry?.typeCode);
  const resumingOtherConcept = s?.current && selected && !(s.current.concept_ids?.includes(selected.concept_id)
    ?? selected.type_codes.includes(s.current.type_code));
  const result = s?.last_result;
  const showResult = result && (!entry?.typeCode || result.type_code === entry.typeCode) && (!selected || !result.type_code || selected.type_codes.includes(result.type_code));

  return <section className="diagnostic-learning" aria-busy={flow.busy}>
    <h2>{selected ? <><MathText text={selected.title} /> 보충 학습</> : selectedType ? <><MathText text={selectedType.name} /> 연습</> : '틀린 유형 연습하기'}</h2>
    {!linked && <p>진단평가에서 틀린 유형을 새 문제로 연습해요. 유형별로 3문제를 연속으로 맞히면 보충 학습이 끝나요.</p>}
    {linked && <nav className="diagnostic-return" aria-label="보충 학습 이동">
      {entry?.roundId && <a href={levelTestRoundHref(entry.roundId)}>← 뒤로</a>}

    </nav>}
    {flow.error && <p role="alert" className="diagnostic-error">{flow.error}</p>}
    <button type="button" disabled={flow.busy} onClick={() => void flow.refresh()}>기록 새로고침</button>
    {flow.previousAnswer && <p role="status" className="diagnostic-card">다른 기기에서 문항이 바뀌었어요. 이전 답은 새 문제에 제출하지 않았어요.<br/>이전 답　<MathText text={flow.previousAnswer}/></p>}
    {linked && flow.busy && !s && <p role="status">보충 학습 기록을 불러오고 있어요.</p>}
    {!s ? <div className="diagnostic-list">
      {!linked && !flow.busy && !flow.error && !flow.records.length && <p>진단평가를 마치면 보충할 유형이 여기에 나타나요.</p>}
      {flow.records.map(record => <button key={record.id} disabled={flow.busy} onClick={() => flow.select(record)}>
        {record.coverage.source === 'level_test' && '레벨테스트 · '}
        중{record.grade}-{record.semester} · {record.phase === 'completed' ? '보충 완료' : record.phase === 'unsupported' ? '연습 문제 준비 중' : '이어서 보충하기'}
        <span>{record.types.filter(t => t.completed).length}/{record.types.length}개 유형 완료</span>
      </button>)}
    </div> : <>
      {!linked && <button type="button" disabled={flow.busy} onClick={() => flow.select(null)}>목록으로</button>}
      {!selected && <h3>중{ s.grade }-{ s.semester } 보충 학습</h3>}
      {selected ? <p className="diagnostic-progress">
        {selected.answered}문제 연습 · {selected.completed_type_count}/{selected.type_codes.length}개 유형 완료
      </p> : <ul className="diagnostic-types">{s.types.map(t => <li key={t.code}>
        <strong><MathText text={t.name} /></strong><span>{t.completed ? '보충 완료' : `목표 수준 ${t.level} · 연속 정답 ${t.streak}/3`}</span>
      </li>)}</ul>}
      {!!s.coverage.unsupported_types.length && <p role="status">{unsupportedPractice}</p>}
      {showResult && <p role="status">{result.correct ? '정답이에요.' : '틀렸어요. 다음 문제에서 다시 연습해요.'}
        {!selected && (result.type_completed ? ' 이 유형의 보충 학습을 마쳤어요!' : ` 연속 정답 ${result.streak}/3`)}</p>}
      {selected?.status === 'practiced' && <p>이 개념의 보충 학습을 마쳤어요.</p>}
      {(s.phase === 'completed' || selectedType?.completed) ? <p>{selectedType ? '이 유형의 보충 학습을 마쳤어요.' : '보충 학습을 모두 마쳤어요.'}</p> : s.current && !wrongType ? <form key={s.current.id} onSubmit={event => {event.preventDefault(); void flow.submit();}} className="diagnostic-card">
        {resumingOtherConcept && <p role="status">이어서 풀던 문제를 마치면 선택한 개념을 연습할 수 있어요.</p>}
        <h3><MathText text={s.current.type_name} /></h3>
        <p>{practiceDifficulty(s.current.diagnostic_difficulty?.effective_level)}</p>
        <div className="diagnostic-question"><MathText text={s.current.question_text}/></div>
        {s.current.geometry_image && <img className="diagnostic-image" src={`/api/diagnostics/${s.id}/image`} alt="이번 문제의 원본 그림"/>}
        <label>답<input autoComplete="off" value={flow.answer} disabled={flow.busy || flow.retrying || flow.stale} onChange={e => flow.setAnswer(e.target.value)} maxLength={1000}/></label>
        <button type="submit" disabled={flow.busy || flow.stale || !flow.answer.trim()}>{flow.retrying ? '같은 답 다시 전송' : '답 제출'}</button>
      </form> : s.phase === 'remediation' ? <>
        {unavailable && <div className="diagnostic-card" role="status"><strong>지금 풀 수 있는 새 문제가 없어요</strong><p>{exhaustedPractice}</p></div>}
        <button type="button" disabled={flow.busy || flow.stale}
          onClick={() => void flow.next(selected?.status === 'practiced' ? undefined : selected?.concept_id, entry?.typeCode)}>
          {selected?.status === 'practiced' ? '다른 개념 연습' : unavailable
            ? '새 문항 다시 확인' : linked && !s.last_result ? '추천 문제 열기' : '다음 문제 풀기'}
        </button>
      </> : null}
    </>}
  </section>;
}
