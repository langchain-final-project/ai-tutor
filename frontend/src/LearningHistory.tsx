import type { HomeRecords } from "./student-home-model";
import { formatRecordDate, questionHistory } from "./web-learning-model";
import { studyTutorHref } from "./web-study-navigation";
import { LearningMath } from "./LearningMath";
import { StudentIcon } from "./StudentIcon";

export function LearningHistory({ data }: { data: HomeRecords }) {
  const items = questionHistory(data.sessions);
  return <section className="learning-question-history" aria-labelledby="learning-history-title">
    <div className="learning-row"><h2 id="learning-history-title">학습 기록</h2><span className="learning-caption">{items.length}문제</span></div>
    <p className="learning-caption">질문한 문제와 튜터링 기록을 최신순으로 확인해요.</p>
    {items.length ? <ul className="learning-history-list">{items.map(({ session, status, explanation }) =>
      <li key={session.id}><a className="learning-card learning-history-item" href={studyTutorHref(session.id, "learning")}>
        <div className="learning-row"><span className={`learning-pill${status === "완료" ? " is-done" : " is-active"}`}>{status}</span>
          <time className="learning-caption" dateTime={session.created_at}>{formatRecordDate(session.created_at)}</time></div>
        <h3>{session.type_match?.selected_type?.source_topic_name || "질문한 문제"}</h3>
        <div className="learning-history-preview"><LearningMath text={session.target_text} /></div>
        <div className="learning-row learning-history-footer"><span className="learning-caption">{explanation}</span><span>{status === "진행중" && session.is_current ? "이어서 풀기" : "기록 보기"}<StudentIcon name="chevron" /></span></div>
      </a></li>)}</ul> : <div className="learning-card learning-empty"><h3>아직 질문한 문제가 없어요</h3>
        <p>문제를 질문하면 이곳에 튜터링 기록이 쌓여요.</p><a className="learning-button" href="#tutor/new?origin=learning">새 문제 질문하기</a></div>}
  </section>;
}
