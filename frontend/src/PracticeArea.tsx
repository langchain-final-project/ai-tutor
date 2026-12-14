import { lazy,Suspense,useEffect,useLayoutEffect,useRef,useState } from "react";
import { PracticeMenu } from "./PracticeMenu";
import { PracticeSemesterSelect } from "./PracticeSemesterSelect";
import { practiceHref,readPracticeLocation,savedPracticeSemester,savePracticeSemester,type PracticeSemester } from "./practice-navigation";
import "./practice-area.css";
import { studyTutorHref, type StudyOrigin } from "./web-study-navigation";
const ConceptBrowser=lazy(()=>import("./ConceptBrowser").then(module=>({default:module.ConceptBrowser})));
const ExamPractice=lazy(()=>import("./ExamPractice").then(module=>({default:module.ExamPractice})));
function initialSemester(userId:string) {try{return savedPracticeSemester(window.sessionStorage,userId);}catch{return "m1-s1" as const;}}
export function PracticeArea({userId,returnTutorId,returnTutorOrigin,returnLevelTest}:{userId:string;returnTutorId?:string;returnTutorOrigin?:StudyOrigin;returnLevelTest?:string}) {
  const [returnLink,setReturnLink]=useState<{href:string;label:string}>();
  useEffect(()=>{
    if(returnTutorId) setReturnLink({href:studyTutorHref(Number(returnTutorId),returnTutorOrigin),label:"풀던 문제로 돌아가기"});
    else if(returnLevelTest) setReturnLink({href:returnLevelTest,label:"레벨테스트 결과로 돌아가기"});
    else if(!location.hash.startsWith("#practice/concepts/")) setReturnLink(undefined);
  },[returnTutorId,returnTutorOrigin,returnLevelTest,location.hash]);
  const [hash,setHash]=useState(()=>location.hash);
  const [remembered,setRemembered]=useState<PracticeSemester>(()=>initialSemester(userId));
  const route=readPracticeLocation(hash,remembered);
  const root=useRef<HTMLElement|null>(null),toolbar=useRef<HTMLDivElement|null>(null);
  useEffect(()=>{const sync=()=>setHash(location.hash);window.addEventListener("hashchange",sync);return()=>window.removeEventListener("hashchange",sync);},[]);
  useLayoutEffect(()=>{
    if(route.mode&&route.missingSemester) {
      // Normalize old menu URLs without adding an extra Back step or changing deep links.
      const target=practiceHref(route.mode,route.semester);
      history.replaceState(history.state,"",location.pathname+location.search+target);
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    }
  },[route.mode,route.missingSemester,route.semester]);
  useEffect(()=>{
    if(!route.mode||route.missingSemester||route.invalidSemester)return;
    setRemembered(route.semester);
    try {savePracticeSemester(window.sessionStorage,userId,route.semester);}catch{/* Keep URL navigation usable. */}
  },[route.mode,route.semester,route.missingSemester,route.invalidSemester,userId]);
  useLayoutEffect(()=>{
    const page=root.current,bar=toolbar.current;
    if(!page||!bar)return;
    const container=page.closest(".student-content");
    const update=()=>{
      const inset=container?parseFloat(getComputedStyle(container).paddingTop)||0:0;
      page.style.setProperty("--practice-scroll-inset",`${-inset}px`);
      page.style.setProperty("--practice-toolbar-height",`${bar.getBoundingClientRect().height}px`);
    };
    update();const observer=new ResizeObserver(update);observer.observe(bar);if(container)observer.observe(container);
    return()=>observer.disconnect();
  },[route.mode]);
  function choose(semester:PracticeSemester) {
    if(!route.mode)return;
    setRemembered(semester);
    try{savePracticeSemester(window.sessionStorage,userId,semester);}catch{/* Answer storage remains independent. */}
    location.hash=practiceHref(route.mode,semester);
  }
  if(!route.mode)return <PracticeMenu semester={remembered}/>;
  const title=route.mode==="grades"?"중간·기말고사 대비하기":"개념과 예제 익히기";
  return <section ref={root} className={`practice-shell is-${route.mode}`} aria-label={title}>
    <header className="practice-heading"><a href="#practice">← 단원 연습</a><h2>{title}</h2></header>
    <div ref={toolbar} className="practice-semester-bar"><PracticeSemesterSelect value={route.semester} onChange={choose}/>{route.mode==="concepts" && returnLink && <a className="practice-tutor-return" href={returnLink.href}>← {returnLink.label}</a>}</div>
    {route.invalidSemester?<div className="practice-invalid"><p>학기를 다시 선택해 주세요.</p><a href={practiceHref(route.mode,route.semester)}>선택한 학기로 이동 →</a></div>
      :route.missingSemester?<p role="status" className="practice-loading">학습 자료를 준비하고 있어요…</p>
      :<div className="practice-existing-content"><Suspense fallback={<p role="status" className="practice-loading">학습 자료를 불러오고 있어요…</p>}>
        {route.mode==="grades"?<ExamPractice userId={userId}/>:<>
          <ConceptBrowser/>
        </>}
      </Suspense></div>}
  </section>;
}
