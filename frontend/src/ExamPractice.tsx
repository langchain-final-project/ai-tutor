import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { gradeExam } from "./exam-grading";
import { saveExamAnswers, webExamStorageId } from "./web-exam-storage";
import { MathFormula } from './components/MathFormula';
import "katex/dist/katex.min.css";
import data from "./data/m1_s1_exams.json";
import gradeThreeSecond from "./data/m3_s2_exams.json";
import { ExamBoxPlot } from "./ExamBoxPlot";
import type { ExamBoxPlotData } from "./ExamBoxPlot";
import gradeThree from "./data/m3_s1_exams.json";
import gradeTwoSecond from "./data/m2_s2_exams.json";
import gradeTwo from "./data/m2_s1_exams.json";
import semesterTwo from "./data/m1_s2_exams.json";
import { GeometryVisual } from "./GeometryVisual";
import type { GeometryData } from "./GeometryVisual";
import { StatisticsVisual } from "./StatisticsVisual";
import type { StatisticsVisualData } from "./statistics-chart";
import { ExamPlot } from "./ExamPlot";
import type { ExamPlotData } from "./ExamPlot";
import { MathText } from "./MathText";
import { ConceptVisual } from "./ConceptVisual";
import type { ConceptVisualData } from "./concept-graph";
import "./concept-browser.css";
import "./exam-practice.css";

type Question = { id:string; number:number; concept_ids:string[]; topic:string; difficulty:string; points:number;
  question:string; latex:string; choices:string[]; answer:string|number; solution:{text:string;latex:string}[]; visual?:ConceptVisualData; geometry?:GeometryData; plot?:ExamPlotData; table?:{caption:string;headers:string[];rows:string[][];layout?:"cross"|"grid"}; statistics?:StatisticsVisualData; boxplot?:ExamBoxPlotData };
type Exam = { id:string; semester:string; kind:string; title:string; scope:string; version?:number; questions:Question[] };
const exams=[...data,...semesterTwo,...gradeTwo,...gradeTwoSecond,...gradeThree,...gradeThreeSecond] as unknown as Exam[];
const base="#practice/grades";
const semesters=[
  {id:'m1-s1',name:'중1 · 1학기',mid:'소인수분해 ~ 일차방정식',final:'좌표와 그래프 ~ 정비례와 반비례'},
  {id:'m1-s2',name:'중1 · 2학기',mid:'기본도형 ~ 작도와 합동',final:'다각형 ~ 통계'},
  {id:'m2-s1',name:'중2 · 1학기',mid:'유리수와 순환소수 ~ 일차부등식',final:'연립일차방정식 ~ 일차함수'},
  {id:'m2-s2',name:'중2 · 2학기',mid:'삼각형의 성질 ~ 사각형의 성질',final:'도형의 닮음 ~ 확률'},
  {id:'m3-s1',name:'중3 · 1학기',mid:'제곱근과 실수 ~ 다항식의 곱셈',final:'인수분해 ~ 이차함수'},
  {id:'m3-s2',name:'중3 · 2학기',mid:'삼각비 ~ 삼각비의 활용',final:'원과 직선 ~ 통계'},
];
const labels=['①','②','③','④','⑤'];
function Formula({text}:{text:string}) {
  return <div className="exam-math"><MathFormula latex={text} displayMode /></div>;
}
function Answer({q}:{q:Question}) {
  return <MathText text={q.choices.length?`${labels[Number(q.answer)]} ${q.choices[Number(q.answer)]}`:String(q.answer)} />;
}
function saved(id:string):Record<string,string> {
  try {const v=JSON.parse(sessionStorage.getItem('didgo-exam-v1-'+id)??'{}');return v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.entries(v).filter((entry):entry is [string,string]=>typeof entry[1]==='string')):{};}catch{return {};}
}
function wasGraded(id:string) {
  try {return sessionStorage.getItem('didgo-exam-graded-v1-'+id)==='true';}catch{return false;}
}
function Paper({exam,solutions,userId}:{exam:Exam;solutions:boolean;userId?:string}) {
  const storageId=webExamStorageId(exam.id+(exam.version?`-revision${exam.version}`:""),userId);
  const [answers,setAnswers]=useState<Record<string,string>>(()=>saved(storageId));
  const latest = useRef(answers);
  const [saveFailed, setSaveFailed] = useState(false);
  const [graded,setGraded]=useState(()=>solutions||wasGraded(storageId));
  const paperRef=useRef<HTMLDivElement>(null),navigationRef=useRef<HTMLDivElement>(null);
  const result=gradeExam(exam.questions,answers);
  function persist(includeGrade: boolean) {
    try {
      const sheet = saveExamAnswers(sessionStorage, storageId, latest.current, includeGrade);
      if (Object.keys(sheet).length !== Object.keys(latest.current).length) {
        latest.current = sheet;
        setAnswers(sheet);
      }
      setSaveFailed(false);
    } catch { setSaveFailed(true); }
  }
  function grade(){ setGraded(true); persist(true); }
  useEffect(()=>{if(solutions && !wasGraded(storageId)) grade();},[solutions,storageId]);
  useLayoutEffect(()=>{
    const nav=navigationRef.current,paper=paperRef.current;if(!nav||!paper)return;
    const update=()=>{const container=paper.closest('.student-content');const inset=container?parseFloat(getComputedStyle(container).paddingTop)||0:0;nav.style.setProperty('--exam-sticky-top',`${-inset}px`);paper.style.setProperty('--exam-navigation-offset',`${nav.getBoundingClientRect().height}px`);};
    update();const observer=new ResizeObserver(update);observer.observe(nav);return()=>observer.disconnect();
  },[graded]);
  const completed=exam.questions.filter(q=>answers[q.id]?.trim()).length;
  const path=`${base}/${exam.semester}/${exam.kind}`;
  function change(id:string,value:string) {
    latest.current = { ...latest.current, [id]: value };
    setAnswers(latest.current);
    persist(false);
  }
  return <div className="exam-paper" ref={paperRef}>
    <a href={`${base}/${exam.semester}`} className="exam-back">← 시험 선택</a>
    <header className="exam-header"><p>시험 대비 · {solutions?'정답과 풀이':'문제지'}</p><h2>{exam.title}{solutions?' 정답과 풀이':''}</h2>
      <p>{exam.scope}</p><p>25문항 · 객관식 20문항 / 단답형 5문항 · 문항당 4점 · 총 100점</p>
    </header>
    <div className="exam-toolbar">
      {solutions?<a className="exam-action" href={path}>문제지로 돌아가기</a>:<><span role="status" aria-live="polite">작성한 답 {completed} / 25</span><a className="exam-action" href={`${path}/answers`} onClick={grade}>정답과 풀이 보기 →</a></>}
    </div>
    {!solutions&&<p className="exam-note">문제를 모두 풀고 정답과 풀이를 확인해 보세요. 시험을 오가는 동안 작성한 답이 유지돼요.</p>}
    <div className="exam-navigation" ref={navigationRef}>
      {saveFailed && <div className="exam-grade-summary" role="alert">답안을 저장하지 못했어요. 이 화면을 닫기 전에 다시 저장해 주세요.
        <button type="button" className="exam-action" onClick={() => persist(graded)}>다시 저장</button>
      </div>}
      {graded&&<p className="exam-grade-summary" role="status"><strong>{result.score} / {result.total}점</strong><span>정답 {result.correct} · 오답 {result.incorrect} · 미응답 {result.unanswered}</span><small>빨간 번호는 오답·미응답이에요.</small></p>}
      <nav className="exam-number-nav" aria-label="문항 바로가기">{exam.questions.map(q=>{
        const status=graded?result.statuses[q.id]:null;
        const label=status==='correct'?'정답':status==='incorrect'?'오답':status==='unanswered'?'미응답':answers[q.id]?.trim()?'답 작성됨':'';
        return <a key={q.id} href={`${path}${solutions?'/answers':''}/${q.number}`} aria-label={`${q.number}번${label?' '+label:''}`} title={`${q.number}번${label?' · '+label:''}`} className={status??(answers[q.id]?.trim()?'answered':'')} data-result={status??undefined}>{q.number}</a>;
      })}</nav>
    </div>
    <div className="exam-questions">{exam.questions.map(q=><article className="exam-question" key={q.id} id={`exam-question-${q.number}`} aria-labelledby={`exam-title-${q.number}`}>
      <h3 id={`exam-title-${q.number}`}>{q.number}번 <small>{q.points}점 · {q.choices.length?'객관식':'단답형'}</small></h3>
      <p className="exam-prompt"><MathText text={q.question} /></p>{q.latex&&<Formula text={q.latex} />}
      {q.table&&<div className="concept-table-scroll"><table className={"concept-data-table"+(q.table.layout?` exam-table-${q.table.layout}`:"")}><caption>{q.table.caption}</caption>{!q.table.layout&&<thead><tr>{q.table.headers.map((h,i)=><th key={i} scope="col"><MathText text={h}/></th>)}</tr></thead>}<tbody>{q.table.rows.map((row,i)=><tr key={i}>{row.map((cell,j)=>j===0&&!q.table?.layout?<th key={j} scope="row"><MathText text={cell}/></th>:<td key={j} className={q.table?.layout==="cross"&&!cell?"exam-empty-cell":undefined}><MathText text={q.table?.layout==="cross"&&cell==="□"?"　":cell}/></td>)}</tr>)}</tbody></table></div>}
      {q.boxplot&&<ExamBoxPlot chart={q.boxplot} />}
      {q.statistics&&<StatisticsVisual visual={q.statistics} />}
      {q.visual&&<ConceptVisual visual={q.visual} />}
      {q.geometry&&<GeometryVisual visual={q.geometry} />}
      {q.plot&&<ExamPlot plot={q.plot} />}
      {q.choices.length>0&&(solutions?<ol className="exam-static-choices">{q.choices.map((c,i)=><li key={i}>{labels[i]} <MathText text={c} /></li>)}</ol>:<fieldset className="exam-choices"><legend className="exam-sr-only">{q.number}번 답 고르기</legend>{q.choices.map((c,i)=><label key={i} className={answers[q.id]===String(i)?'selected':''}><input type="radio" name={q.id} value={i} checked={answers[q.id]===String(i)} onChange={()=>change(q.id,String(i))}/><span>{labels[i]}</span><MathText text={c} /></label>)}</fieldset>)}
      {!solutions&&!q.choices.length&&<label className="exam-short-answer">나의 답<input type="text" maxLength={500} autoComplete="off" value={answers[q.id]??''} onChange={e=>change(q.id,e.target.value)} placeholder={/[a-z]/i.test(String(q.answer))?"수식은 x^2처럼 입력하세요":"답을 입력하세요"} /></label>}
      {solutions&&<div className="exam-solution"><p className={`exam-result-label ${result.statuses[q.id]}`}>{result.statuses[q.id]==='correct'?'정답입니다.':result.statuses[q.id]==='incorrect'?'오답입니다.':'답을 작성하지 않았어요.'}</p><p><strong>나의 답</strong> <MathText text={answers[q.id]?.trim()?(q.choices.length?`${labels[Number(answers[q.id])]} ${q.choices[Number(answers[q.id])]}`:answers[q.id]):'미작성'}/></p><p className="exam-correct-answer"><strong>정답</strong> <Answer q={q}/></p><h4>풀이</h4><ol>{q.solution.map((s,i)=><li key={i}><p><MathText text={s.text}/></p>{s.latex&&<Formula text={s.latex}/>}</li>)}</ol><p className="exam-note">관련 개념 · {q.topic}</p></div>}
    </article>)}</div>
    <footer className="exam-footer"><a className="exam-action" href={solutions?path:`${path}/answers`} onClick={solutions?undefined:grade}>{solutions?'문제지로 돌아가기':'정답과 풀이 보기 →'}</a><a href={`${base}/${exam.semester}`} className="exam-back">← 시험 선택</a></footer>
  </div>;
}
export function ExamPractice({userId}:{userId?:string}={}){
  const [hash,setHash]=useState(()=>location.hash);
  useEffect(()=>{const sync=()=>setHash(location.hash);window.addEventListener('hashchange',sync);return()=>window.removeEventListener('hashchange',sync);},[]);
  const parts=hash.replace(/^#practice\/grades\/?/,'').split('/').filter(Boolean);
  const [semesterId,kind,page,anchor]=parts;
  const semester=semesters.find(s=>s.id===semesterId);
  const exam=exams.find(e=>e.semester===semesterId&&e.kind===kind);
  const solutions=page==='answers';
  const question=solutions?anchor:page;
  useEffect(()=>{if(question&&/^\d+$/.test(question))document.getElementById(`exam-question-${question}`)?.scrollIntoView({block:'start'});else {document.querySelector('.exam-practice')?.closest('.student-content')?.scrollTo({top:0});window.scrollTo({top:0});}},[hash,question]);
  return <section className="exam-practice"><nav className="exam-breadcrumb" aria-label="시험 대비 위치"><a href="#practice">단원 연습</a><span>/</span><a href={base}>시험 대비</a>{semester&&<><span>/</span><a href={`${base}/${semester.id}`}>{semester.name}</a></>}</nav>
    {exam?<Paper key={`${userId??"legacy"}:${exam.id}`} exam={exam} solutions={solutions} userId={userId}/>:semester?<><a href={base} className="exam-back">← 학기 선택</a><h2>{semester.name} 시험 대비</h2><div className="exam-picker">{(['midterm','final'] as const).map(k=><div className="exam-option" key={k}><h3>{k==='midterm'?'중간고사':'기말고사'}</h3><p>{semester[k==='midterm'?'mid':'final']}</p><p>25문항</p>{exams.some(e=>e.semester===semester.id)?<a className="exam-action" href={`${base}/${semester.id}/${k}`}>문제 풀기 →</a>:<span className="exam-note">준비 중</span>}</div>)}</div></>:<><h2>중간·기말고사 대비</h2><div className="exam-semesters">{semesters.map(s=><a href={`${base}/${s.id}`} className="exam-option" key={s.id}><h3>{s.name}</h3><p>중간 · {s.mid}</p><p>기말 · {s.final}</p><span>{exams.some(e=>e.semester===s.id)?'문제 선택 →':'준비 중 · 범위 보기 →'}</span></a>)}</div></>}
  </section>;
}
