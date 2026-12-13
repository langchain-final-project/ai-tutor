import { StudentIcon } from "./StudentIcon";
import { practiceHref, savedPracticeSemester } from "./practice-navigation";
import "./practice-area.css";
import "./home-overview.css";

export function HomeOverview({ userId }: { userId: string }) {
  let semester;
  try { semester = savedPracticeSemester(window.sessionStorage, userId); }
  catch { semester = savedPracticeSemester({ getItem: () => null }, userId); }

  return <nav className="home-overview-cards" aria-label="홈 학습 선택">
    <a className="practice-menu-card home-overview-card" href="#history/notes">
      <span className="practice-menu-number" aria-hidden="true">01</span>
      <span className="practice-menu-badge">배운 내용 다시 보기</span>
      <h2>복습 노트</h2>
      <p>풀었던 문제와 풀이를 다시 살펴봐요.</p>
      <span className="practice-menu-link">복습 노트 열기 <StudentIcon name="arrow" /></span>
    </a>
    <a className="practice-menu-card home-overview-card is-concepts" href={practiceHref("concepts", semester)}>
      <span className="practice-menu-number" aria-hidden="true">02</span>
      <span className="practice-menu-badge">기본 개념</span>
      <h2>개념 학습</h2>
      <p>개념과 예제를 익히고 연습해요.</p>
      <span className="practice-menu-link">개념 살펴보기 <StudentIcon name="arrow" /></span>
    </a>
    <a className="practice-menu-card home-overview-card" href="#level-test">
      <span className="practice-menu-number" aria-hidden="true">03</span>
      <span className="practice-menu-badge">실력 확인</span>
      <h2>레벨 테스트</h2>
      <p>현재 배우는 단원까지 10문제로 확인해요.</p>
      <span className="practice-menu-link">테스트 살펴보기 <StudentIcon name="arrow" /></span>
    </a>
  </nav>;
}
