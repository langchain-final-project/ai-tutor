import { useEffect, useRef, useState } from "react";
import { ApiError } from "./auth";
import { LearningMath } from "./LearningMath";
import { MathText } from "./MathText";
import { readablePlainText } from "./content-display";
import { QuestionDialog } from "./QuestionDialog";
import { StudentIcon } from "./StudentIcon";
import { levelTestConceptHref } from "./conceptLinks";
import { remediationTargets, levelJudgements, pendingAnswerHelp } from "./level-remediation";
import {
  levelTestApi, levelTestImageHref, levelTestMessage, levelTestPracticeHref, levelTestPracticeProgress,
  levelTestRequestId, levelTestRoundHref,
  type LevelTestItem, type LevelTestRound, type LevelTestSummary, type LevelTestOverview,
} from "./level-test-api";
import { formatRecordDate } from "./web-learning-model";
import { useLevelTestRound, type LevelTestLeaveGuard } from "./useLevelTestRound";
import "./level-test.css";
import "./level-result-view.css";

export function useLevelTestOverview(loginUrl: string, refreshKey = 0) {
  const [data, setData] = useState<LevelTestOverview | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    setError("");
    levelTestApi.overview(abort.signal).then(value => {
      if (!abort.signal.aborted) setData(value);
    }).catch(failure => {
      if (abort.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) location.replace(loginUrl);
      else setError(levelTestMessage(failure));
    });
    return () => abort.abort();
  }, [loginUrl, refreshKey, retry]);
  return { data, error, retry: () => setRetry(value => value + 1) };
}

function Trouble({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="level-error" role="alert">
    <p>{message}</p>
    {retry && <button className="level-button" type="button" onClick={retry}>다시 시도</button>}
  </div>;
}

function Start({ loginUrl }: { loginUrl: string }) {
  const overview = useLevelTestOverview(loginUrl);
  const [unit, setUnit] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const request = useRef<{ id: string; unit: string } | null>(null);
  const starting = useRef(false);
  const data = overview.data;
  const unitId = unit ?? data?.current_unit_id ?? "";
  const chosen = data?.scope_options.find(option => option.id === unitId);
  const groups = new Map<string, NonNullable<typeof data>["scope_options"]>();
  for (const option of data?.scope_options ?? []) {
    const term = `중${option.grade} · ${option.semester}학기`;
    const existing = groups.get(term) ?? [];
    groups.set(term, [...existing, option]);
  }

  async function start() {
    if (!chosen?.available || starting.current) return;
    starting.current = true;
    setBusy(true);
    setError("");
    // 같은 단원의 시작 요청을 재시도할 때 중복 출제를 막도록 요청 ID 유지
    if (request.current?.unit !== unitId) request.current = { unit: unitId, id: levelTestRequestId() };
    try {
      const round = await levelTestApi.start(unitId, request.current.id);
      location.hash = levelTestRoundHref(round.id);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) location.replace(loginUrl);
      else setError(levelTestMessage(failure));
    } finally {
      starting.current = false;
      setBusy(false);
    }
  }

  return <div className="level-layout">
    <header className="level-page-heading">
      <div className="level-intro">
        <h2>배운 범위에서 지금 실력을 확인해요</h2>
        <p>10문제에 답하고, 제출 후 정답과 풀이를 확인해요.</p>
      </div>
      <a className="level-history-button" href="#history/tests">지난 결과 보기</a>
    </header>
    {overview.error && <Trouble message={overview.error} retry={overview.retry} />}
    {!data && !overview.error && <p className="level-notice" role="status">시험 범위를 불러오고 있어요.</p>}
    {data?.active_round && <section className="level-card level-start">
      <div><h2>{data.active_round.number}회차 이어 풀기</h2><p>{data.active_round.scope_label}</p></div>
      <p>{data.active_round.answered_count} / 10문제에 답을 저장했어요.</p>
      <a className="level-button is-primary" href={levelTestRoundHref(data.active_round.id)}>이어서 풀기 <StudentIcon name="arrow" /></a>
    </section>}
    {data && !data.active_round && <section className="level-card level-start">
      <div><h2>현재 배우는 대단원</h2><p>중1 첫 대단원부터 선택한 대단원까지 출제해요.</p></div>
      <label className="level-field" htmlFor="level-unit">대단원 선택
        <select id="level-unit" value={unitId} disabled={busy} onChange={event => { setUnit(event.target.value); setError(""); }}>
          <option value="">대단원을 선택해 주세요</option>
          {[...groups].map(([term, options]) => <optgroup key={term} label={term}>
            {options.map(option => <option key={option.id} value={option.id} disabled={!option.available}>
              {option.label}{option.available ? "" : " · 준비 중"}
            </option>)}
          </optgroup>)}
        </select>
      </label>
      {error && <Trouble message={error} />}
      <button className="level-button is-primary" type="button" disabled={busy || !chosen?.available} onClick={() => { void start(); }}>
        {busy ? "시험지를 준비하고 있어요…" : "레벨테스트 시작"} <StudentIcon name="arrow" />
      </button>
    </section>}
  </div>;
}

export function LevelTestHistory({ results, loading, error, retry }: {
  results: LevelTestSummary[]; loading: boolean; error: string; retry: () => void;
}) {
  return <section className="level-layout level-history" aria-labelledby="level-history-title">
    <header className="level-row"><h2 id="level-history-title">완료한 레벨테스트</h2><a className="level-button" href="#level-test">레벨테스트 열기</a></header>
    {error && <Trouble message={error} retry={retry} />}
    {loading && !error && <p className="level-notice" role="status">테스트 결과를 불러오고 있어요.</p>}
    {!loading && !error && !results.length && <div className="level-card level-empty">
      <StudentIcon name="history" /><p>완료한 레벨테스트가 없어요.</p>
    </div>}
    {!!results.length && <ul className="level-history-list">
      {results.map(result => {
        const progress = levelTestPracticeProgress(result.remediation);
        return <li key={result.id}>
          <a className="level-card level-history-link" href={levelTestRoundHref(result.id)}>
            <div><strong>레벨테스트 {result.number}회차</strong><p>{result.scope_label}</p>
              {progress && <p>{progress}</p>}</div>
            <div><strong>{result.score ? `${result.score.correct} / ${result.score.total} 정답` : "채점 결과 확인 중"}</strong>
              <time dateTime={result.submitted_at ?? result.created_at}>{formatRecordDate(result.submitted_at ?? result.created_at)}</time></div>
            <StudentIcon name="chevron" />
          </a>
        </li>;
      })}
    </ul>}
  </section>;
}

function Prompt({ roundId, item }: { roundId: string; item: LevelTestItem }) {
  const image = levelTestImageHref(roundId, item);
  return <div className="level-prompt">
    <LearningMath text={item.question_text} />
    {image && <img src={image} alt="문제에 제시된 그림" />}
  </div>;
}

type RoundProps = { userId: string; loginUrl: string; returnItem?: string; canLeave: LevelTestLeaveGuard };

function Round({ initialRound, userId, loginUrl, returnItem, canLeave }: RoundProps & { initialRound: LevelTestRound }) {
  const flow = useLevelTestRound(initialRound, loginUrl, userId, canLeave);
  const { round, drafts, saveStatus, submitting, error, conflict } = flow;
  const [index, setIndex] = useState(() => {
    const restored = initialRound.items.findIndex(item => drafts[item.id]);
    return restored >= 0 ? restored : Math.max(0, initialRound.items.findIndex(item => !item.answer.trim()));
  });
  const [confirm, setConfirm] = useState(false);
  const questionHeading = useRef<HTMLHeadingElement>(null);
  const item = round.items[index];
  const answers = round.items.map(value => drafts[value.id]?.answer ?? value.answer);
  const answered = answers.filter(value => value.trim()).length;
  const empty = round.items.length - answered;
  const missing = answers.flatMap((answer, index) => answer.trim() ? [] : [index]);

  function move(next: number) {
    void flow.save();
    setIndex(next);
    window.requestAnimationFrame(() => questionHeading.current?.focus());
  }

  if (round.state === "submitted") return <Result round={round} loginUrl={loginUrl} returnItem={returnItem} submissionNotice={error} />;
  if (!item) return <Trouble message="시험 문항을 불러오지 못했어요." />;
  const saveMessage = {
    saved: "답안 저장 완료",
    waiting: "답안을 저장할 예정이에요.",
    saving: "답안 저장 중…",
    failed: "답안을 저장하지 못했어요.",
    restored: "이 탭에서 저장하지 못한 답을 복구했어요. 답안을 확인하고 다시 저장해 주세요.",
    conflict: "다른 기기에서 수정한 답안이 있어요.",
  }[saveStatus];

  return <div className="level-layout level-taking">
    <header className="level-round-header">
      <div><h2>{round.number}회차</h2><p>{round.scope_label}</p></div>
      <div className="level-progress"><strong>{answered} / {round.items.length} 답변</strong>
        <progress aria-label="답변한 문항" max={round.items.length} value={answered} /></div>
    </header>
    <nav className="level-question-nav" aria-labelledby="level-nav-title">
      <h2 id="level-nav-title">문항 이동</h2>
      <ol>{round.items.map((value, position) => <li key={value.id}>
        <button type="button" className={answers[position]?.trim() ? "has-answer" : ""}
          aria-label={`${position + 1}번 ${answers[position]?.trim() ? "답변함" : "미응답"}`}
          aria-current={position === index ? "step" : undefined} disabled={submitting} onClick={() => move(position)}>
          {position + 1}
        </button>
      </li>)}</ol>
    </nav>
      <section className="level-card level-question" aria-labelledby="level-question-heading">
        <div className="level-row">
          <h2 id="level-question-heading" ref={questionHeading} tabIndex={-1}>{index + 1}번 문제</h2>
          <span className="level-question-position">{index + 1} / {round.items.length}</span>
        </div>
        <Prompt roundId={round.id} item={item} />
        <label className="level-field" htmlFor="level-answer">내 답
          <input id="level-answer" name="answer" type="text" autoComplete="off" spellCheck={false} maxLength={1000}
            value={answers[index]} disabled={submitting}
            onChange={event => flow.edit(item.id, event.target.value)}
            onBlur={() => { void flow.save(); }}
            onKeyDown={event => { if (event.key === "Enter" && !event.nativeEvent.isComposing && index + 1 < round.items.length) move(index + 1); }} />
        </label>
        <div className="level-save-state">
          <span role="status" className={saveStatus === "failed" || saveStatus === "conflict" ? "is-error" : undefined}>{saveMessage}</span>
          {(saveStatus === "failed" || saveStatus === "restored") && <button type="button" className="level-text-link" onClick={() => { void flow.save(); }}>다시 저장</button>}
        </div>
        {conflict && <div className="level-conflict" role="alert">
          <strong>{round.items.indexOf(conflict) + 1}번 문제의 답을 선택해 주세요.</strong>
          <div><span>이 기기</span><LearningMath text={drafts[conflict.id].answer.trim() || "미응답"} /></div>
          <div><span>다른 기기에서 저장한 답</span><LearningMath text={conflict.answer.trim() || "미응답"} /></div>
          <div className="level-dialog-buttons">
            <button type="button" className="level-button" onClick={flow.keepLocalAnswer}>이 기기 답 유지</button>
            <button type="button" className="level-button is-primary" onClick={flow.chooseServerAnswers}>저장된 답 사용</button>
          </div>
        </div>}
        <div className="level-row">
          <button className="level-button" type="button" disabled={index === 0 || submitting} onClick={() => move(index - 1)}>이전 문제</button>
          <button className="level-button" type="button" disabled={index + 1 === round.items.length || submitting} onClick={() => move(index + 1)}>다음 문제 <StudentIcon name="arrow" /></button>
        </div>
      </section>
    <button className="level-button is-primary level-submit" type="button" disabled={submitting || saveStatus === "conflict"}
          onClick={() => setConfirm(true)}>
          {submitting ? "채점하고 있어요…" : "전체 제출"}
    </button>
    {error && !conflict && <Trouble message={error} />}
    <QuestionDialog open={confirm && !conflict} title={empty ? "아직 답하지 않은 문항이 있어요" : "답안을 제출할까요?"} close={() => setConfirm(false)} locked={submitting}>
      <p>전체 {answers.length}문항 중 {answered}문항에 답했어요.</p>
      {empty > 0 && <div className="level-missing">{missing.map(i =>
        <button type="button" key={i} className="level-button" onClick={() => { setConfirm(false); move(i); }}>{i + 1}번으로 이동</button>)}</div>}
      <p>{empty ? "미응답 문항은 오답에 포함돼요." : "제출 후에는 답을 바꿀 수 없어요."}</p>
      <div className="level-dialog-buttons">
        <button type="button" className="level-button" onClick={() => setConfirm(false)}>다시 확인</button>
        <button type="button" className="level-button is-primary" onClick={() => { setConfirm(false); void flow.submit(); }}>{empty ? "그대로 제출" : "제출하기"}</button>
      </div>
    </QuestionDialog>
  </div>;
}

export function LevelTestRemediationPanel({ round, showHeading = true }: { round: LevelTestRound; showHeading?: boolean }) {
  const remediation = round.remediation;
  if (!remediation?.concepts.length && !remediation?.types?.length) return null;
  const targets = remediationTargets(remediation);
  return <section className="level-results" aria-labelledby={showHeading ? "level-remediation-title" : undefined} aria-label={showHeading ? undefined : "개념별 보충 학습"}>
    {showHeading && <h2 id="level-remediation-title">개념별 보충 학습</h2>}
    <ul className="level-history-list">
      {targets.map(concept => {
        const href = levelTestPracticeHref(remediation.assessment_id, round.id, concept.concept_id, concept.type_code);
        const lesson = concept.status === "unavailable" && concept.relatedIds.map(id => {
          const item = round.items?.find(value => value.concepts?.some(card => card.concept_id === id));
          return item && levelTestConceptHref(id, round.id, item.id);
        }).find(Boolean);
        return <li className="level-card level-practice-item" key={concept.type_code ?? concept.concept_id}>
          <div>
            <h3><MathText text={concept.title} /></h3>
            <p className="level-notice">{concept.status === "practiced" ? "보충 완료"
              : concept.status === "unavailable" ? "추천 문항 준비 중" : "보충할 유형"}
              {concept.answered > 0 && ` · ${concept.answered}문제 연습`}
            </p>
            {lesson && <a className="level-button" href={lesson}>개념과 예제 보기</a>}
          </div>
          {concept.status !== "practiced" && href && <a className="level-button" href={href}
            aria-label={`${readablePlainText(concept.title)} ${concept.status === "unavailable" ? "문항 다시 확인하기" : "틀린 유형 연습하기"}`}>
            {concept.status === "unavailable" ? "문항 다시 확인하기" : "틀린 유형 연습하기"} <StudentIcon name="arrow" />
          </a>}
        </li>;
      })}
    </ul>
  </section>;
}

function Result({ round, loginUrl, returnItem, submissionNotice }: { round: LevelTestRound; loginUrl: string; returnItem?: string; submissionNotice?: string }) {
  const hasPractice = Boolean(round.remediation?.concepts.length || round.remediation?.types?.length);
  const [resultView, setResultView] = useState<"concepts" | "questions">(() => returnItem || !hasPractice ? "questions" : "concepts");
  const [expanded, setExpanded] = useState<string | undefined>(returnItem);
  const [onlyWrong, setOnlyWrong] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<string | null>(null);
  const starting = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const score = round.score;
  const questions = round.items.map((item, index) => ({ item, number: index + 1 }));
  const wrong = questions.filter(({ item }) => item.judgement === "incorrect" || item.judgement === "unanswered");
  useEffect(() => {
    if (returnItem) {
      setResultView("questions");
      setExpanded(returnItem);
      setOnlyWrong(false);
      const frame = window.requestAnimationFrame(() => document.getElementById(`level-result-${returnItem}`)?.scrollIntoView({ block: "nearest" }));
      return () => window.cancelAnimationFrame(frame);
    }
    else {
      heading.current?.closest("main")?.scrollTo({ top: 0 });
      heading.current?.focus({ preventScroll: true });
    }
  }, [returnItem]);

  async function next() {
    if (starting.current) return;
    starting.current = true;
    setBusy(true);
    setError("");
    request.current ??= levelTestRequestId();
    try {
      const value = await levelTestApi.next(round.id, request.current);
      location.hash = levelTestRoundHref(value.id);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) location.replace(loginUrl);
      else setError(levelTestMessage(failure));
    } finally {
      starting.current = false;
      setBusy(false);
    }
  }

  return <div className="level-layout">
    <header className="level-banner level-result-header">
      <div><p className="level-caption">{round.scope_label}</p><h2 ref={heading} tabIndex={-1}>{round.number}회차 테스트 결과</h2></div>
      {score && <div className="level-score"><strong>{score.correct}</strong><span> / {score.total} 정답</span></div>}
      {score && <ul className="level-score-list">
        <li>정답 <strong>{score.correct}</strong></li>
        <li>오답 <strong>{score.incorrect}</strong></li>
        <li>오답 중 미응답 <strong>{score.unanswered}</strong></li>
        <li>{levelJudgements.pending} <strong>{score.pending}</strong></li>
      </ul>}
      <button type="button" className="level-button is-primary" disabled={busy} onClick={() => { void next(); }}>
        {busy ? "문제를 준비하고 있어요…" : "다음 테스트 10문제 풀기"} <StudentIcon name="arrow" />
      </button>
    </header>
    {submissionNotice && <p className="level-notice" role="status">{submissionNotice}</p>}
    {error && <Trouble message={error} />}
    <div className="level-result-tabs" role="tablist" aria-label="테스트 결과 보기" onKeyDown={event => {
      const tabs = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
      const current = tabs.indexOf(document.activeElement as HTMLButtonElement);
      const target = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
        : event.key === "ArrowRight" ? (current + 1) % tabs.length
        : event.key === "ArrowLeft" ? (current - 1 + tabs.length) % tabs.length : -1;
      if (target < 0) return;
      event.preventDefault();
      setResultView(target === 0 ? "concepts" : "questions");
      tabs[target].focus();
    }}>
      <button type="button" role="tab" id="level-concepts-tab" aria-selected={resultView === "concepts"}
        aria-controls="level-concepts-panel" tabIndex={resultView === "concepts" ? 0 : -1}
        onClick={() => setResultView("concepts")}>개념별 보충 학습</button>
      <button type="button" role="tab" id="level-questions-tab" aria-selected={resultView === "questions"}
        aria-controls="level-questions-panel" tabIndex={resultView === "questions" ? 0 : -1}
        onClick={() => setResultView("questions")}>문항별 풀이</button>
    </div>
    {resultView === "concepts" && <div className="level-result-concepts" id="level-concepts-panel" role="tabpanel" aria-labelledby="level-concepts-tab">
      {hasPractice ? <LevelTestRemediationPanel round={round} showHeading={false} />
        : <p className="level-notice">보충 학습으로 연결된 개념이 없어요.</p>}
    </div>}
    {resultView === "questions" && <section className="level-results" id="level-questions-panel" role="tabpanel" aria-labelledby="level-questions-tab">
      <header className="level-row"><h2 id="level-results-title">문항별 풀이</h2>
        {!!wrong.length && <button type="button" className="level-button" aria-pressed={onlyWrong} onClick={() => {
          setOnlyWrong(value => !value);
          if (!onlyWrong) setExpanded(wrong[0].item.id);
        }}>{onlyWrong ? "전체 문항 보기" : "틀린 문제·해설 보기"}</button>}
      </header>
      {(onlyWrong ? wrong : questions).map(({ item, number }) => {
        const open = expanded === item.id;
        const judgement = item.judgement ?? "pending";
        const panel = `level-result-panel-${number}`;
        return <article id={`level-result-${item.id}`} className="level-card level-result-item" key={item.id}>
          <button className="level-result-toggle" type="button" aria-expanded={open} aria-controls={panel}
            onClick={() => setExpanded(open ? undefined : item.id)}>
            <span><strong>{number}번</strong>{item.type_name && <MathText text={item.type_name} />}</span>
            <span className={`level-pill is-${judgement}`}>{levelJudgements[judgement]}</span>
            <StudentIcon name="chevron" />
          </button>
          <div id={panel} hidden={!open} className="level-result-detail">
            {open && <>
              <Prompt roundId={round.id} item={item} />
              <dl className="level-answers"><div><dt>내 답</dt><dd><LearningMath text={item.answer || "미응답"} /></dd></div>
                <div><dt>정답</dt><dd><LearningMath text={item.expected_answer || "확인 중"} /></dd></div></dl>
              {judgement === "pending" && <p className="level-notice">{pendingAnswerHelp}</p>}
              {!!item.solution_steps?.length && <section className="level-explanation">
                <h3>전체 풀이</h3><ol>{item.solution_steps.map((step, position) => <li key={position}><LearningMath text={step} /></li>)}</ol>
              </section>}
              {item.concepts?.slice(0, 1).map(concept => {
                const link = levelTestConceptHref(concept.concept_id, round.id, item.id);
                return <section className="level-concept" key={concept.concept_id}>
                  <div><h3><MathText text={concept.title} /></h3><LearningMath text={concept.definition} /></div>
                  {link && <a href={link} className="level-button">개념·예제 보기 <StudentIcon name="arrow" /></a>}
                </section>;
              })}
            </>}
          </div>
        </article>;
      })}
    </section>}
    <a className="level-text-link" href="#history/tests">← 테스트 결과 목록</a>
  </div>;
}

function RoundLoader({ id, ...props }: RoundProps & { id: string }) {
  const { loginUrl } = props;
  const [round, setRound] = useState<LevelTestRound | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    setError("");
    levelTestApi.round(id, abort.signal).then(value => {
      if (!abort.signal.aborted) setRound(value);
    }).catch(failure => {
      if (abort.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) location.replace(loginUrl);
      else setError(levelTestMessage(failure));
    });
    return () => abort.abort();
  }, [id, loginUrl, retry]);
  if (error) return <div className="level-layout"><Trouble message={error} retry={() => setRetry(value => value + 1)} />
    <a className="level-text-link" href="#level-test">← 레벨테스트</a></div>;
  if (!round) return <p className="level-notice" role="status">레벨테스트를 불러오고 있어요.</p>;
  return <Round initialRound={round} {...props} />;
}

export function LevelTestScreen({ id, ...props }: RoundProps & { id?: string }) {
  // 학생이나 회차가 바뀌면 이전 편집 상태가 섞이지 않도록 화면 재생성
  return id ? <RoundLoader key={`${props.userId}:${id}`} id={id} {...props} /> : <Start loginUrl={props.loginUrl} />;
}
