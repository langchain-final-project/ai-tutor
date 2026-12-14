import { useEffect, useRef, useState } from "react";
import { MathFormula } from './components/MathFormula';
import { MathText } from "./MathText";
import "katex/dist/katex.min.css";
import numberConcepts from "./data/m1_s1_u01_concepts.json";
import numberExercises from "./data/m1_s1_u01_exercises.json";
import rationalConcepts from "./data/m1_s1_u02_concepts.json";
import rationalExercises from "./data/m1_s1_u02_exercises.json";
import expressionConcepts from "./data/m1_s1_u03_concepts.json";
import expressionExercises from "./data/m1_s1_u03_exercises.json";
import coordinateConcepts from "./data/m1_s1_u04_concepts.json";
import coordinateExercises from "./data/m1_s1_u04_exercises.json";
import geometryConcepts from "./data/m1_s2_u05_concepts.json";
import geometryExercises from "./data/m1_s2_u05_exercises.json";
import planeConcepts from "./data/m1_s2_u06_concepts.json";
import planeExercises from "./data/m1_s2_u06_exercises.json";
import solidConcepts from "./data/m1_s2_u07_concepts.json";
import solidExercises from "./data/m1_s2_u07_exercises.json";
import statisticsConcepts from "./data/m1_s2_u08_concepts.json";
import statisticsExercises from "./data/m1_s2_u08_exercises.json";
import m2RationalConcepts from "./data/m2_s1_u01_concepts.json";
import m2RationalExercises from "./data/m2_s1_u01_exercises.json";
import m2ExpressionConcepts from "./data/m2_s1_u02_concepts.json";
import m2ExpressionExercises from "./data/m2_s1_u02_exercises.json";
import m2InequalityConcepts from "./data/m2_s1_u03_concepts.json";
import m2InequalityExercises from "./data/m2_s1_u03_exercises.json";
import m2SystemConcepts from "./data/m2_s1_u04_concepts.json";
import m2SystemExercises from "./data/m2_s1_u04_exercises.json";
import m2FunctionConcepts from "./data/m2_s1_u05_concepts.json";
import m2FunctionExercises from "./data/m2_s1_u05_exercises.json";
import m2ShapeConcepts from "./data/m2_s2_u06_concepts.json";
import m2ShapeExercises from "./data/m2_s2_u06_exercises.json";
import m2SimilarityConcepts from "./data/m2_s2_u07_concepts.json";
import m2SimilarityExercises from "./data/m2_s2_u07_exercises.json";
import m2PythagorasConcepts from "./data/m2_s2_u08_concepts.json";
import m2PythagorasExercises from "./data/m2_s2_u08_exercises.json";
import m2ProbabilityConcepts from "./data/m2_s2_u09_concepts.json";
import m2ProbabilityExercises from "./data/m2_s2_u09_exercises.json";
import m3RealConcepts from "./data/m3_s1_u01_concepts.json";
import m3RealExercises from "./data/m3_s1_u01_exercises.json";
import m3FactorConcepts from "./data/m3_s1_u02_concepts.json";
import m3FactorExercises from "./data/m3_s1_u02_exercises.json";
import m3QuadraticConcepts from "./data/m3_s1_u03_concepts.json";
import m3QuadraticExercises from "./data/m3_s1_u03_exercises.json";
import m3FunctionConcepts from "./data/m3_s1_u04_concepts.json";
import m3FunctionExercises from "./data/m3_s1_u04_exercises.json";
import m3TrigConcepts from "./data/m3_s2_u05_concepts.json";
import m3TrigExercises from "./data/m3_s2_u05_exercises.json";
import m3CircleConcepts from "./data/m3_s2_u06_concepts.json";
import m3CircleExercises from "./data/m3_s2_u06_exercises.json";
import m3StatisticsConcepts from "./data/m3_s2_u07_concepts.json";
import m3StatisticsExercises from "./data/m3_s2_u07_exercises.json";
import { StatisticsVisual } from "./StatisticsVisual";
import type { StatisticsVisualData } from "./statistics-chart";
import { GeometryVisual } from "./GeometryVisual";
import type { GeometryData } from "./GeometryVisual";
import { ConceptVisual } from "./ConceptVisual";
import type { ConceptVisualData } from "./concept-graph";
import "./concept-browser.css";

type TableVisualData = { type: string; caption: string; headers: string[]; rows: (string | number)[][] };
type Explanation = { title: string; definition: string; rules?: string[]; notes?: string[];
  examples?: { description: string; latex?: string }[]; visuals?: (ConceptVisualData | GeometryData | TableVisualData | StatisticsVisualData)[] };
type Concept = Explanation & { concept_id: string };
type ConceptUnit = { sections: { title: string; subsections: {
  title: string; concepts: Concept[]; references?: Explanation[];
}[] }[] };
const geometryDocument = geometryConcepts as unknown as ConceptUnit;
const planeDocument = planeConcepts as unknown as ConceptUnit;
const solidDocument = solidConcepts as unknown as ConceptUnit;
const statisticsDocument = statisticsConcepts as unknown as ConceptUnit;
const m2InequalityDocument = m2InequalityConcepts as unknown as ConceptUnit;
const m2ShapeDocument = m2ShapeConcepts as unknown as ConceptUnit;
const m2SimilarityDocument = m2SimilarityConcepts as unknown as ConceptUnit;
const m2PythagorasDocument = m2PythagorasConcepts as unknown as ConceptUnit;
const m2ProbabilityDocument = m2ProbabilityConcepts as unknown as ConceptUnit;
const m3RealDocument = m3RealConcepts as unknown as ConceptUnit;
const m3FactorDocument = m3FactorConcepts as unknown as ConceptUnit;
const m3QuadraticDocument = m3QuadraticConcepts as unknown as ConceptUnit;
const m3FunctionDocument = m3FunctionConcepts as unknown as ConceptUnit;
const m3TrigDocument = m3TrigConcepts as unknown as ConceptUnit;
const m3CircleDocument = m3CircleConcepts as unknown as ConceptUnit;
const m3StatisticsDocument = m3StatisticsConcepts as unknown as ConceptUnit;
type ExerciseImage = { src: string; alt: string; caption?: string; crop_bottom_percent?: number };
type Exercise = { id: string; source_id: string; source_kind: string; source_label: string; question: string; latex?: string;
  images?: ExerciseImage[]; solution_images?: ExerciseImage[];
  tables?: { caption: string; headers: string[]; rows: string[][] }[];
  choices?: { label: string; text?: string; latex?: string }[];
  solution: { text: string; latex: string }[]; answer_latex?: string; answer_text?: string };

const base = "#practice/concepts";
const semesterUrl = `${base}/m1-s1`;
const groups = {
  numbers: { semester: "m1-s1", title: "1. 수와 계산", shortTitle: "수와 계산", lessons: ["u01", "u02"] },
  coordinates: { semester: "m1-s1", title: "3. 좌표평면과 그래프", shortTitle: "좌표평면과 그래프", lessons: ["u04-coordinates", "u04-proportions"] },
  geometry: { semester: "m1-s2", title: "1. 기본 도형", shortTitle: "기본 도형", lessons: ["u05-basic", "u05-construction"] },
  plane: { semester: "m1-s2", title: "2. 평면도형", shortTitle: "평면도형", lessons: ["u06-polygons", "u06-circles"] },
  solid: { semester: "m1-s2", title: "3. 입체도형", shortTitle: "입체도형", lessons: ["u07-solids", "u07-measurement"] },
  "m2-numbers": { semester: "m2-s1", title: "1. 수와 계산", shortTitle: "수와 계산", lessons: ["m2-u01", "m2-u02"] },
  "m2-equations": { semester: "m2-s1", title: "2. 부등식과 연립방정식", shortTitle: "부등식과 연립방정식", lessons: ["m2-u03", "m2-u04"] },
  "m2-shapes": { semester: "m2-s2", title: "1. 도형의 성질", shortTitle: "도형의 성질", lessons: ["m2-u06-triangles", "m2-u06-quadrilaterals"] },
  "m2-similarity": { semester: "m2-s2", title: "2. 도형의 닮음과 피타고라스 정리", shortTitle: "도형의 닮음과 피타고라스 정리", lessons: ["m2-u07", "m2-u08"] },
  "m2-probability": { semester: "m2-s2", title: "3. 확률", shortTitle: "확률", lessons: ["m2-u09-counting", "m2-u09-probability"] },
  "m3-real": { semester: "m3-s1", title: "1. 실수와 그 연산", shortTitle: "실수와 그 연산", lessons: ["m3-u01-roots", "m3-u01-calculation"] },
  "m3-equations": { semester: "m3-s1", title: "2. 인수분해와 이차방정식", shortTitle: "인수분해와 이차방정식", lessons: ["m3-u02", "m3-u03"] },
  "m3-trigonometry": { semester: "m3-s2", title: "1. 삼각비", shortTitle: "삼각비", lessons: ["m3-u05-ratios", "m3-u05-applications"] },
  "m3-circles": { semester: "m3-s2", title: "2. 원의 성질", shortTitle: "원의 성질", lessons: ["m3-u06-lines", "m3-u06-angles"] },
  "m3-statistics": { semester: "m3-s2", title: "3. 통계", shortTitle: "통계", lessons: ["m3-u07-dispersion", "m3-u07-scatter"] },
} as const;
type GroupKey = keyof typeof groups;
const numbersUrl = `${semesterUrl}/numbers`;
const coordinatesUrl = `${semesterUrl}/coordinates`;
type ExerciseDocument = { by_concept_id: Record<string, Exercise[]>; sources: { id: string; filename: string; title: string }[] };
function prepareLesson(title: string, unitDocument: ConceptUnit, exerciseDocument: ExerciseDocument, group?: GroupKey, semester = group ? groups[group].semester : "m1-s1") {
  const allConcepts = unitDocument.sections.flatMap((section) =>
    section.subsections.flatMap((subsection) => subsection.concepts));
  const exampleNumbers = new Map<string, number>();
  for (const concept of allConcepts) {
    for (const exercise of exerciseDocument.by_concept_id[concept.concept_id] ?? []) {
      exampleNumbers.set(exercise.id, exampleNumbers.size + 1);
    }
  }
  return { title, unitDocument, exerciseDocument, allConcepts, exampleNumbers, group, semester };
}
const lessons = {
  "m3-u07-dispersion": prepareLesson("대푯값과 산포도", { sections: m3StatisticsDocument.sections.map(section => ({ ...section, subsections: section.subsections.filter(subsection => subsection.title === "산포도") })).filter(section => section.subsections.length > 0) }, m3StatisticsExercises, "m3-statistics"),
  "m3-u07-scatter": prepareLesson("산점도", { sections: m3StatisticsDocument.sections.map(section => ({ ...section, subsections: section.subsections.filter(subsection => subsection.title === "상자그림과 산점도") })).filter(section => section.subsections.length > 0) }, m3StatisticsExercises, "m3-statistics"),
  "m3-u06-lines": prepareLesson("원과 직선", { sections: m3CircleDocument.sections.map(section => ({ ...section, subsections: section.subsections.filter(subsection => subsection.title === "원과 직선") })).filter(section => section.subsections.length > 0) }, m3CircleExercises, "m3-circles"),
  "m3-u06-angles": prepareLesson("원주각", { sections: m3CircleDocument.sections.map(section => ({ ...section, subsections: section.subsections.filter(subsection => subsection.title === "원주각") })).filter(section => section.subsections.length > 0) }, m3CircleExercises, "m3-circles"),
  "m3-u05-ratios": prepareLesson("삼각비", { sections: m3TrigDocument.sections.map(section => ({ ...section, subsections: section.subsections.filter(subsection => subsection.title === "삼각비") })).filter(section => section.subsections.length > 0) }, m3TrigExercises, "m3-trigonometry"),
  "m3-u05-applications": prepareLesson("삼각비의 활용", { sections: m3TrigDocument.sections.map(section => ({ ...section, subsections: section.subsections.filter(subsection => subsection.title === "삼각비의 활용") })).filter(section => section.subsections.length > 0) }, m3TrigExercises, "m3-trigonometry"),
  "m3-u04": prepareLesson("3. 이차함수", m3FunctionDocument, m3FunctionExercises, undefined, "m3-s1"),
  "m3-u02": prepareLesson("다항식의 곱셈과 인수분해", m3FactorDocument, m3FactorExercises, "m3-equations"),
  "m3-u03": prepareLesson("이차방정식", m3QuadraticDocument, m3QuadraticExercises, "m3-equations"),
  "m3-u01-roots": prepareLesson("제곱근과 실수", { sections: m3RealDocument.sections.filter(section => section.title === "제곱근과 실수") }, m3RealExercises, "m3-real"),
  "m3-u01-calculation": prepareLesson("근호를 포함한 식의 계산", { sections: m3RealDocument.sections.filter(section => section.title === "근호를 포함한 식의 계산") }, m3RealExercises, "m3-real"),
  "m2-u09-counting": prepareLesson("경우의 수", { sections: m2ProbabilityDocument.sections.filter(section => section.title === "경우의 수") }, m2ProbabilityExercises, "m2-probability"),
  "m2-u09-probability": prepareLesson("확률", { sections: m2ProbabilityDocument.sections.filter(section => section.title === "확률") }, m2ProbabilityExercises, "m2-probability"),
  "m2-u07": prepareLesson("도형의 닮음", m2SimilarityDocument, m2SimilarityExercises, "m2-similarity"),
  "m2-u08": prepareLesson("피타고라스 정리", m2PythagorasDocument, m2PythagorasExercises, "m2-similarity"),
  "m2-u06-triangles": prepareLesson("삼각형의 성질", { sections: m2ShapeDocument.sections.filter(section => section.title === "삼각형의 성질") }, m2ShapeExercises, "m2-shapes"),
  "m2-u06-quadrilaterals": prepareLesson("사각형의 성질", { sections: m2ShapeDocument.sections.filter(section => section.title === "사각형의 성질") }, m2ShapeExercises, "m2-shapes"),
  "m2-u05": prepareLesson("3. 일차함수", m2FunctionConcepts, m2FunctionExercises, undefined, "m2-s1"),
  "m2-u03": prepareLesson("일차부등식", m2InequalityDocument, m2InequalityExercises, "m2-equations"),
  "m2-u04": prepareLesson("연립일차방정식", m2SystemConcepts, m2SystemExercises, "m2-equations"),
  "m2-u01": prepareLesson("유리수와 순환소수", m2RationalConcepts, m2RationalExercises, "m2-numbers"),
  "m2-u02": prepareLesson("식의 계산", m2ExpressionConcepts, m2ExpressionExercises, "m2-numbers"),
  u08: prepareLesson("4. 통계", statisticsDocument, statisticsExercises, undefined, "m1-s2"),
  "u07-solids": prepareLesson("다면체와 회전체", { sections: solidDocument.sections.filter(section => section.title === "다면체와 회전체") }, solidExercises, "solid"),
  "u07-measurement": prepareLesson("입체도형의 겉넓이와 부피", { sections: solidDocument.sections.filter(section => section.title === "입체도형의 겉넓이와 부피") }, solidExercises, "solid"),
  "u06-polygons": prepareLesson("다각형", { sections: planeDocument.sections.filter(section => section.title === "다각형") }, planeExercises, "plane"),
  "u06-circles": prepareLesson("원과 부채꼴", { sections: planeDocument.sections.filter(section => section.title === "원과 부채꼴") }, planeExercises, "plane"),
  "u05-basic": prepareLesson("기본 도형", { sections: geometryDocument.sections.filter(section => section.title === "기본도형") }, geometryExercises, "geometry"),
  "u05-construction": prepareLesson("작도와 합동", { sections: geometryDocument.sections.filter(section => section.title === "작도와 합동") }, geometryExercises, "geometry"),
  u01: prepareLesson("소인수분해", numberConcepts, numberExercises, "numbers"),
  u02: prepareLesson("정수와 유리수", rationalConcepts, rationalExercises, "numbers"),
  u03: prepareLesson("문자와 식", expressionConcepts, expressionExercises),
  "u04-coordinates": prepareLesson("좌표평면과 그래프", {
    sections: coordinateConcepts.sections.filter((section) => section.title === "좌표와 그래프"),
  }, coordinateExercises, "coordinates"),
  "u04-proportions": prepareLesson("정비례와 반비례", {
    sections: coordinateConcepts.sections.filter((section) => section.title === "정비례와 반비례"),
  }, coordinateExercises, "coordinates"),
};
type LessonKey = keyof typeof lessons;

function MathExpression({ latex }: { latex: string }) {
  return <div className="concept-math"><MathFormula latex={latex} displayMode /></div>;
}

function ConceptTable({ table }: { table: TableVisualData }) {
  return <div className="concept-table-scroll"><table className="concept-data-table">
    <caption><MathText text={String(table.caption)} /></caption><thead><tr>{table.headers.map((header,index)=><th scope="col" key={index}><MathText text={String(header)} /></th>)}</tr></thead>
    <tbody>{table.rows.map((row,r)=><tr key={r}>{row.map((cell,c)=>c===0?<th scope="row" key={c}><MathText text={String(cell)} /></th>:<td key={c}><MathText text={String(cell)} /></td>)}</tr>)}</tbody>
  </table></div>;
}

function ExpandableFigure({children}: {children: React.ReactNode}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [zoom, setZoom] = useState(0);
  return <div className="concept-expand">
    {children}
    <button type="button" className="concept-expand-open" onClick={() => {
      setZoom(1);
      dialog.current?.showModal();
    }}>그림 크게 보기</button>
    <dialog ref={dialog} className="concept-zoom" aria-label="그림 확대" onClose={() => setZoom(0)}>
      <div className="concept-zoom-controls">
        <button type="button" aria-label="축소" disabled={zoom <= 1} onClick={() => setZoom(zoom - 0.5)}>−</button>
        <span aria-live="polite">{zoom * 100}%</span>
        <button type="button" aria-label="확대" disabled={zoom >= 3} onClick={() => setZoom(zoom + 0.5)}>＋</button>
        <button type="button" onClick={() => dialog.current?.close()}>닫기</button>
      </div>
      <div className="concept-zoom-scroll">{zoom > 0 && <div style={{width: String(zoom * 100) + "%"}}>{children}</div>}</div>
    </dialog>
  </div>;
}

function ExplanationContent({ content }: { content: Explanation }) {
  return <>
    <p className="concept-definition"><MathText text={content.definition} /></p>
    {!!content.rules?.length && <ul className="concept-rules">
      {content.rules.map((rule, index) => <li key={index}><MathText text={rule} /></li>)}
    </ul>}
    {!!content.examples?.length && <div className="concept-illustrations" aria-label="개념 설명 예시">
      {content.examples.map((example, index) => <div key={index}>
        <p><MathText text={example.description} /></p>{example.latex && <MathExpression latex={example.latex} />}
      </div>)}
    </div>}
    {content.visuals?.map((visual, index) => <ExpandableFigure key={index}>{visual.type === "table"
      ? <ConceptTable table={visual as TableVisualData} key={index} />
      : visual.type === "stem_and_leaf" || visual.type === "statistics_chart"
      ? <StatisticsVisual visual={visual as StatisticsVisualData} key={index} />
      : visual.type.startsWith("geometry_")
      ? <GeometryVisual visual={visual as GeometryData} context={{title: content.title, index}} key={index} />
      : <ConceptVisual visual={visual as ConceptVisualData} key={index} />}</ExpandableFigure>)}
    {content.notes?.map((note, index) => <p key={index} className="concept-note">참고 · <MathText text={note} /></p>)}
  </>;
}

function ExerciseImages({ images }: { images?: ExerciseImage[] }) {
  return images?.map((image) => <ExpandableFigure key={image.src}><figure className="concept-source-figure">
    {image.crop_bottom_percent ? <div className="concept-source-crop" style={{ width: 550, aspectRatio: `550 / ${245 * (1-image.crop_bottom_percent/100)}` }}>
      <img src={image.src} alt={image.alt} decoding="async" />
    </div> : <img src={image.src} alt={image.alt} decoding="async" />}
    <figcaption>{image.caption && <span><MathText text={image.caption} /></span>}
    </figcaption>
  </figure></ExpandableFigure>);
}

function ExerciseCard({ exercise, number }: { exercise: Exercise; number: number | undefined }) {
  const [expanded, setExpanded] = useState(false);
  const solutionId = `solution-${exercise.id}`;
  return <section className="concept-exercise" aria-labelledby={`exercise-${exercise.id}`}>
    <div className="concept-exercise-heading">
      <h4 id={`exercise-${exercise.id}`}>예제 {number}</h4>
    </div>
    <p><MathText text={exercise.question} /></p>
    {exercise.latex && <MathExpression latex={exercise.latex} />}
    <ExerciseImages images={exercise.images} />
    {exercise.tables?.map((table, index) => <div className="concept-table-scroll" key={index}>
      <table className="concept-data-table"><caption><MathText text={String(table.caption)} /></caption>
        <thead><tr>{table.headers.map((header, i) => <th scope="col" key={i}><MathText text={String(header)} /></th>)}</tr></thead>
        <tbody>{table.rows.map((row, r) => <tr key={r}>{row.map((cell, c) =>
          c === 0 ? <th scope="row" key={c}><MathText text={String(cell)} /></th> : <td key={c}><MathText text={String(cell)} /></td>)}</tr>)}</tbody>
      </table>
    </div>)}
    {exercise.choices && <ul className="concept-choices" aria-label="보기 및 문항">
      {exercise.choices.map((choice) => <li key={choice.label}>
        <span className="concept-choice-label">{choice.label}</span>
        <div>{choice.text && <p><MathText text={choice.text} /></p>}{choice.latex && <MathExpression latex={choice.latex} />}</div>
      </li>)}
    </ul>}
    <button type="button" className="concept-solution-toggle" aria-expanded={expanded}
      aria-controls={solutionId} onClick={() => setExpanded(!expanded)}>
      {expanded ? "닫기" : "풀이"}
    </button>
    <div id={solutionId} hidden={!expanded} className="concept-solution">
      {expanded && <>
        <h5>풀이</h5>
        <ol>{exercise.solution.map((step, index) => <li key={index}>
          <p><MathText text={step.text} /></p>{step.latex && <MathExpression latex={step.latex} />}
        </li>)}</ol>
        <ExerciseImages images={exercise.solution_images} />
        <div className="concept-answer"><strong>정답</strong>
          {exercise.answer_text && <p><MathText text={exercise.answer_text} /></p>}
          {exercise.answer_latex && <MathExpression latex={exercise.answer_latex} />}
        </div>
      </>}
    </div>
  </section>;
}

function useConceptLocation() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const sync = () => setHash(location.hash);
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  return hash;
}

export function ConceptBrowser() {
  const hash = useConceptLocation();
  const page = useRef<HTMLDivElement>(null);
  const parts = hash.slice(1).split("/");
  const semester = parts[2];
  const unit = parts[3];
  const selectedConcept = parts[4];
  const semesterUrl = `${base}/${semester ?? "m1-s1"}`;
  const semesterLabel = `중${semester?.startsWith("m3-") ? "3" : semester?.startsWith("m2-") ? "2" : "1"} · ${semester?.endsWith("s2") ? "2" : "1"}학기`;
  const validSemester = ["m1-s1", "m1-s2", "m2-s1", "m2-s2", "m3-s1", "m3-s2"].includes(semester);
  const candidateLesson = Object.hasOwn(lessons, unit ?? "") ? lessons[unit as LessonKey] : undefined;
  const lesson = candidateLesson?.semester === semester ? candidateLesson : undefined;
  const showLesson = !!lesson;
  const candidateGroup = Object.hasOwn(groups, unit ?? "") ? groups[unit as GroupKey] : undefined;
  const selectedGroup = candidateGroup?.semester === semester ? candidateGroup : undefined;
  const currentGroup = lesson?.group ? groups[lesson.group] : selectedGroup;
  const groupUrl = lesson?.group ? `${semesterUrl}/${lesson.group}` : `${semesterUrl}/${unit}`;
  const unitUrl = `${semesterUrl}/${unit}`;

  useEffect(() => {
    if (lesson && selectedConcept && lesson.allConcepts.some((card) => card.concept_id === selectedConcept)) {
      document.getElementById(selectedConcept)?.scrollIntoView({ block: "start" });
    } else {
      page.current?.closest("main")?.scrollTo({ top: 0 });
    }
  }, [hash, selectedConcept, lesson]);

  return <div className="concept-browser" ref={page}>
    <nav className="concept-breadcrumbs" aria-label="현재 개념 위치">
      <a href="#practice">단원 연습</a><span>/</span>
      <a href={base} aria-current={!semester ? "page" : undefined}>기본 개념</a>
      {semester && <><span>/</span><a href={semesterUrl} aria-current={!unit ? "page" : undefined}>{semesterLabel}</a></>}
      {currentGroup && <><span>/</span>
        <a href={groupUrl} aria-current={selectedGroup ? "page" : undefined}>{currentGroup.title}</a></>}
      {lesson && <><span>/</span><span aria-current="page">{lesson.title}</span></>}
    </nav>

    {!semester ? <>
      <div className="concept-page-intro"><span className="concept-eyebrow">기본부터 한 걸음씩</span>
        <h2>어느 학기의 개념을 살펴볼까요?</h2>
        <p>학년과 학기를 고른 뒤, 배우고 싶은 단원을 선택해요.</p>
      </div>
      <div className="concept-term-grid">
        {[1, 2, 3].map((grade) => <section className="concept-term-card" key={grade}>
          <span className="concept-grade-mark">0{grade}</span><h3>중학교 {grade}학년</h3>
          <div>{[1, 2].map((term) => <a className="concept-term-option" href={`${base}/m${grade}-s${term}`} key={term}>{grade}-{term} <span>{term}학기 →</span></a>)}</div>
        </section>)}
      </div>
      <p className="concept-pilot-note">중1부터 중3까지 모든 학기·단원의 기본 개념을 살펴볼 수 있어요.</p>
    </> : !validSemester || (unit && !showLesson && !selectedGroup) ? <div className="concept-empty">
      <h2>아직 준비 중인 학기 또는 단원이에요.</h2><a href={base}>학년·학기 다시 선택하기 →</a>
    </div> : !unit ? <>
      <div className="concept-page-intro"><span className="concept-eyebrow">{semesterLabel}</span>
        <h2>배우고 싶은 단원을 골라요</h2><p>목차 순서대로 읽어도, 궁금한 단원부터 시작해도 좋아요.</p></div>
      <div className="concept-unit-list">
        {semester === "m3-s2" ? <>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m3-trigonometry`}>
            <span className="concept-unit-number">01</span><div><h3>삼각비</h3><p>삼각비 · 삼각비의 활용</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m3-circles`}>
            <span className="concept-unit-number">02</span><div><h3>원의 성질</h3><p>원과 직선 · 원주각</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m3-statistics`}>
            <span className="concept-unit-number">03</span><div><h3>통계</h3><p>대푯값과 산포도 · 산점도</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
        </> : semester === "m3-s1" ? <>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m3-real`}>
            <span className="concept-unit-number">01</span><div><h3>실수와 그 연산</h3><p>제곱근과 실수 · 근호를 포함한 식의 계산</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m3-equations`}>
            <span className="concept-unit-number">02</span><div><h3>인수분해와 이차방정식</h3><p>다항식의 곱셈과 인수분해 · 이차방정식</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m3-u04`}>
            <span className="concept-unit-number">03</span><div><h3>이차함수</h3><p>이차함수와 그래프 · 평행이동 · 이차함수의 식 구하기</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
        </> : semester === "m2-s2" ? <>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m2-shapes`}>
            <span className="concept-unit-number">01</span><div><h3>도형의 성질</h3><p>삼각형의 성질 · 사각형의 성질</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m2-similarity`}>
            <span className="concept-unit-number">02</span><div><h3>도형의 닮음과 피타고라스 정리</h3><p>도형의 닮음 · 피타고라스 정리</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m2-probability`}>
            <span className="concept-unit-number">03</span><div><h3>확률</h3><p>경우의 수 · 확률</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
        </> : semester === "m2-s1" ? <>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m2-numbers`}>
            <span className="concept-unit-number">01</span><div><h3>수와 계산</h3><p>유리수와 순환소수 · 식의 계산</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m2-equations`}>
            <span className="concept-unit-number">02</span><div><h3>부등식과 연립방정식</h3><p>일차부등식 · 연립일차방정식</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/m2-u05`}>
            <span className="concept-unit-number">03</span><div><h3>일차함수</h3><p>함수와 그래프 · 일차함수의 식과 활용 · 일차방정식과의 관계</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
        </> : semester === "m1-s2" ? <>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/geometry`}>
            <span className="concept-unit-number">01</span><div><h3>기본 도형</h3><p>기본 도형 · 작도와 합동</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/plane`}>
            <span className="concept-unit-number">02</span><div><h3>평면도형</h3><p>다각형 · 원과 부채꼴</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/solid`}>
            <span className="concept-unit-number">03</span><div><h3>입체도형</h3><p>다면체와 회전체 · 겉넓이와 부피</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
          <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/u08`}>
            <span className="concept-unit-number">04</span><div><h3>통계</h3><p>대푯값 · 자료의 정리와 해석 · 상대도수</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
        </> : <>
        <a className="concept-unit-option concept-unit-option--ready" href={numbersUrl}>
          <span className="concept-unit-number">01</span><div><h3>수와 계산</h3>
            <p>소인수분해 · 정수와 유리수</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
        <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/u03`}>
          <span className="concept-unit-number">02</span><div><h3>문자와 식</h3>
            <p>문자의 사용과 식 · 일차방정식</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
        <a className="concept-unit-option concept-unit-option--ready" href={coordinatesUrl}>
          <span className="concept-unit-number">03</span><div><h3>좌표평면과 그래프</h3>
            <p>좌표평면과 그래프 · 정비례와 반비례</p></div><span className="concept-unit-count" aria-hidden="true">&gt;</span></a>
        </>}
      </div>
    </> : selectedGroup ? <>
      <div className="concept-page-intro"><span className="concept-eyebrow">{semesterLabel}</span>
        <h2>{selectedGroup.title}</h2><p>배우고 싶은 소단원을 골라요.</p></div>
      <div className="concept-unit-list">{selectedGroup.lessons.map((key, index) => {
        const item = lessons[key];
        return <a className="concept-unit-option concept-unit-option--ready" href={`${semesterUrl}/${key}`} key={key}>
          <span className="concept-unit-number">0{index + 1}</span><div><h3>{item.title}</h3>
            <p>{item.unitDocument.sections.map((section) => section.title).join(" · ")}</p></div>
          <span className="concept-unit-count" aria-hidden="true">&gt;</span></a>;
      })}</div>

    </> : lesson ? <>
      <header className="concept-page-intro"><span className="concept-eyebrow">{semesterLabel}{currentGroup ? ` / ${currentGroup.title}` : ""}</span>
        <h2>{lesson.title}</h2>

      </header>
      <details className="concept-toc" open>
        <summary>이 단원의 목차</summary>
        <div className="concept-toc-groups">{lesson.unitDocument.sections.map((section) => <section key={section.title}>
          <h3>{section.title}</h3><ul>{section.subsections.map((subsection) => <li key={subsection.title}>
            <a href={`${unitUrl}/${subsection.concepts[0].concept_id}`}>{subsection.title}
              <span aria-hidden="true">&gt;</span></a>
          </li>)}</ul>
        </section>)}</div>
      </details>
      <div className="concept-lesson">{lesson.unitDocument.sections.map((section) => <section key={section.title}>
        <h2 className="concept-section-title">{section.title}</h2>
        {section.subsections.map((subsection) => <section className="concept-subsection" key={subsection.title}>
          <h3>{subsection.title}</h3>
          {subsection.concepts.map((concept) => <article className="concept-card" id={concept.concept_id} key={concept.concept_id}>
            <header className="concept-card-heading"><span className="concept-label">개념</span>
              <h4><MathText text={concept.title} /></h4></header>
            <ExplanationContent content={concept} />
            {(lesson.exerciseDocument.by_concept_id[concept.concept_id] ?? []).map((exercise) =>
              <ExerciseCard key={exercise.id} exercise={exercise} number={lesson.exampleNumbers.get(exercise.id)} />)}
          </article>)}
          {"references" in subsection && subsection.references?.map((reference, index) => <aside className="concept-reference" key={index}>
            <h4>함께 알아두기 · <MathText text={reference.title} /></h4><ExplanationContent content={reference} />
          </aside>)}
        </section>)}
      </section>)}</div>
      <footer className="concept-lesson-end"><p>{lesson.title} 개념을 모두 살펴봤어요.</p>
        <a href={currentGroup ? groupUrl : semesterUrl}>{currentGroup ? `${currentGroup.shortTitle} 목차로 돌아가기` : "학기 목차로 돌아가기"} →</a>
        <small>예제 출처 · 실력키우기 제외
          {lesson.exerciseDocument.sources.map((source) => <span className="concept-source" key={source.id}>{source.title} · {source.filename}</span>)}
          번호가 있는 본문 예제와 설명 예시를 구분해 표시했어요. 개념마다 최대 2개씩 연결했어요.
        </small>
      </footer>
    </> : null}
  </div>;
}
