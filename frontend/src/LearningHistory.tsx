import type { HomeRecords } from "./student-home-model";
import { formatRecordDate, questionHistory, recordTimestamp } from "./web-learning-model";
import { studyTutorHref } from "./web-study-navigation";
import { LearningMath } from "./LearningMath";
import { StudentIcon } from "./StudentIcon";
import { levelTestPracticeProgress, levelTestRoundHref, type LevelTestSummary } from "./level-test-api";

export function LearningHistory({ data, levelTests = [] }: { data: HomeRecords; levelTests?: LevelTestSummary[] }) {
  const items = [
    ...questionHistory(data.sessions).map(item => ({ kind: "tutor" as const, at: item.session.created_at, item })),
    ...levelTests.map(item => ({ kind: "test" as const, at: item.submitted_at ?? item.created_at, item })),
  ].sort((left, right) => Date.parse(recordTimestamp(right.at)) - Date.parse(recordTimestamp(left.at)));
  const latest = items.find(entry => entry.kind === "test");
  const remainingConcepts = latest?.item.remediation?.concepts.filter(concept => concept.status === "needs_practice").length ?? 0;
  return <section className="learning-question-history" aria-labelledby="learning-history-title">
    <div className="learning-row"><h2 id="learning-history-title">학습 기록</h2><span className="learning-caption">{items.length}건</span></div>
    <p className="learning-caption">질문한 문제와 레벨테스트를 최신순으로 확인해요.</p>
    {latest && remainingConcepts > 0 && <section className="learning-card learning-row learning-level-practice" aria-labelledby="learning-level-practice-title">
      <div><h3 id="learning-level-practice-title">레벨테스트 보충 학습</h3>
        <p className="learning-caption">{levelTestPracticeProgress(latest.item.remediation)}</p></div>
      <a className="learning-button" href={levelTestRoundHref(latest.item.id)}>추천 문제 보기 <StudentIcon name="chevron" /></a>
    </section>}
    {items.length ? <ul className="learning-history-list">{items.map(entry => {
      if (entry.kind === "test") {
        const progress = levelTestPracticeProgress(entry.item.remediation);
        return <li key={`test-${entry.item.id}`}><a className="learning-card learning-history-item" href={levelTestRoundHref(entry.item.id)}>
          <div className="learning-row"><span className="learning-pill is-done">레벨테스트</span>
            <time className="learning-caption" dateTime={entry.at}>{formatRecordDate(entry.at)}</time></div>
          <h3>{entry.item.number}회차 테스트 결과</h3><p>{entry.item.scope_label}</p>
          {progress && <p className="learning-caption">{progress}</p>}
          <div className="learning-row learning-history-footer">
            <span className="learning-caption">{entry.item.score ? `${entry.item.score.total}문제 중 ${entry.item.score.correct}개 정답` : "채점 결과 확인 중"}</span>
            <span>결과 보기<StudentIcon name="chevron" /></span></div>
        </a></li>;
      }
      const { session, status, explanation } = entry.item;
      return <li key={`tutor-${session.id}`}><a className="learning-card learning-history-item" href={studyTutorHref(session.id, "learning")}>
        <div className="learning-row"><span className={`learning-pill${status === "완료" ? " is-done" : " is-active"}`}>{status}</span>
          <time className="learning-caption" dateTime={session.created_at}>{formatRecordDate(session.created_at)}</time></div>
        <h3>{session.type_match?.selected_type?.source_topic_name || "질문한 문제"}</h3>
        <div className="learning-history-preview"><LearningMath text={session.target_text} /></div>
        <div className="learning-row learning-history-footer"><span className="learning-caption">{explanation}</span><span>{status === "진행중" && session.is_current ? "이어서 풀기" : "기록 보기"}<StudentIcon name="chevron" /></span></div>
      </a></li>;
    })}</ul> : <div className="learning-card learning-empty"><h3>아직 학습 기록이 없어요</h3>
        <p>문제를 질문하거나 레벨테스트를 제출하면 기록이 남아요.</p><a className="learning-button" href="#tutor/new?origin=learning">새 문제 질문하기</a></div>}
  </section>;
}
