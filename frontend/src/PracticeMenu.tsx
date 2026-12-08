import { StudentIcon } from "./StudentIcon";
import { practiceHref,type PracticeSemester } from "./practice-navigation";
export function PracticeMenu({semester}:{semester:PracticeSemester}) {
  return <div className="practice-menu">
    <header className="practice-menu-heading"><p>단원 연습</p><h2>무엇을 연습할까요?</h2></header>
    <nav className="practice-menu-cards" aria-label="단원 연습 선택">
      <a className="practice-menu-card" href={practiceHref("grades",semester)}>
        <span className="practice-menu-number" aria-hidden="true">01</span><span className="practice-menu-badge">학기별 시험</span>
        <h3>중간·기말고사 대비하기</h3><span className="practice-menu-link">시험 선택하기 <StudentIcon name="arrow"/></span>
      </a>
      <a className="practice-menu-card is-concepts" href={practiceHref("concepts",semester)}>
        <span className="practice-menu-number" aria-hidden="true">02</span><span className="practice-menu-badge">기본 개념</span>
        <h3>개념과 예제 익히기</h3><span className="practice-menu-link">개념 찾아보기 <StudentIcon name="arrow"/></span>
      </a>
    </nav>
  </div>;
}
