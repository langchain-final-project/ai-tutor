import { useId } from "react";
import { coordinateNumber, readDrawingPayload } from "../tutor-drawing";
import type { TutorAnswerProps, TutorDrawing } from "../tutor-drawing";

type Group = { name: string; values: string; height: string };

type Inquiry = {
  kind: "statistical_inquiry";
  question: string;
  measure: string;
  method: string;
  groups: [Group, Group];
  comparison: string;
};

type Props = TutorAnswerProps & { givenGroups?: TutorDrawing["inquiry_groups"] };

function field(value: unknown) {
  return typeof value === "string" ? value : "";
}

function groupFields(value: unknown): Group {
  const group = value && typeof value === "object" ? value as Partial<Group> : {};
  return { name: field(group.name), values: field(group.values), height: field(group.height) };
}

function readInquiry(text: string, givenGroups: Props["givenGroups"]): Inquiry {
  const payload = readDrawingPayload(text);
  const values = payload?.kind === "statistical_inquiry" ? payload : {};
  const groups: unknown[] = Array.isArray(values.groups) ? values.groups : [];
  return {
    kind: "statistical_inquiry",
    question: field(values.question), measure: field(values.measure), method: field(values.method),
    groups: [{ ...groupFields(groups[0]), ...givenGroups?.[0] }, { ...groupFields(groups[1]), ...givenGroups?.[1] }],
    comparison: field(values.comparison),
  };
}

const planFields = [
  { field: "question", label: "비교 질문", maxLength: 55 },
  { field: "measure", label: "측정 항목과 단위", maxLength: 28 },
  { field: "method", label: "두 집단의 자료를 모은 방법", maxLength: 62 },
] as const;

const groupFieldsList = [
  { field: "name", label: "이름", maxLength: 18, placeholder: undefined },
  { field: "values", label: "측정값", maxLength: 72, placeholder: "12, 16, 14" },
  { field: "height", label: "평균으로 나타낸 막대 높이", maxLength: 24, placeholder: "14 또는 43/3" },
] as const;

function MeanChart({ groups }: { groups: Inquiry["groups"] }) {
  const label = useId();
  const heights = groups.map(group => coordinateNumber(group.height));
  const max = Math.max(1, ...heights.map(height => height ?? 0));
  return <svg className="tutor-drawing-plot" viewBox="0 0 320 175" role="img" aria-labelledby={label}>
    <title id={label}>입력한 두 집단의 평균 막대그래프</title>
    <rect className="tutor-drawing-field" x="34" y="10" width="264" height="128" />
    <path className="tutor-drawing-axis" d="M34 10 V138 H298" />
    <g className="tutor-drawing-ticks"><text x="24" y="142" textAnchor="end">0</text></g>
    {groups.map((group, index) => {
      const x = 100 + 130 * index;
      const value = heights[index];
      const bar = value !== null && value >= 0 ? 105 * value / max : null;
      return <g key={index} className="tutor-drawing-ticks">
        {bar !== null && <>
          <rect x={x - 27} y={138 - bar} width="54" height={bar} fill="#2159a7" />
          <text x={x} y={132 - bar} textAnchor="middle">{group.height}</text>
        </>}
        <text x={x} y="156" textAnchor="middle">{group.name || `집단 ${index + 1}`}</text>
      </g>;
    })}
  </svg>;
}

export function TutorStatisticalInquiry({ givenGroups, text, disabled, feedback, wrong, onChange }: Props) {
  const draft = readInquiry(text, givenGroups);
  const update = (next: Inquiry) => onChange(`@drawing ${JSON.stringify(next)}`);
  return <fieldset className="tutor-drawing" disabled={disabled}>
    <legend>통계 탐구</legend>
    {!givenGroups && <><div className="tutor-drawing-controls">
      {planFields.map(({ field: key, label, maxLength }) => <label className="solution-label" key={key}>
        {label}
        <input className="solution-input" maxLength={maxLength} value={draft[key]}
          onChange={event => update({ ...draft, [key]: event.target.value })} />
      </label>)}
    </div>
    <p>사람의 이름 없이 집단별 측정값 3~8개를 쉼표로 구분해 적으세요.</p></>}
    {draft.groups.map((group, index) => <div key={index} className="tutor-drawing-controls" role="group" aria-label={`집단 ${index + 1}`}>
      {givenGroups && <p>{group.name} · {group.values}</p>}
      {groupFieldsList.filter(({ field: key }) => !givenGroups || key === "height")
        .map(({ field: key, label, maxLength, placeholder }) => <label className="solution-label" key={key}>
        {`집단 ${index + 1} ${label}`}
        <input className="solution-input" placeholder={givenGroups ? undefined : placeholder} maxLength={maxLength} value={group[key]} onChange={event => {
          const groups: Inquiry["groups"] = [...draft.groups];
          groups[index] = { ...group, [key]: event.target.value };
          update({ ...draft, groups });
        }} />
      </label>)}
    </div>)}
    <MeanChart groups={draft.groups} />
    <label className="solution-label">평균 비교 결과
      <select className="solution-input" value={draft.comparison} onChange={event => update({ ...draft, comparison: event.target.value })}>
        <option value="">선택하세요</option>
        <option value="first">{draft.groups[0].name || "집단 1"}의 평균이 더 커요</option>
        <option value="second">{draft.groups[1].name || "집단 2"}의 평균이 더 커요</option>
        <option value="same">두 집단의 평균이 같아요</option>
      </select>
    </label>
    {!givenGroups && <p>두 집단에서 같은 단위와 방법으로 측정했는지 돌아보세요.</p>}
    {feedback && <p className={`solution-notice${wrong ? " is-error" : ""}`} role="status">{feedback}</p>}
  </fieldset>;
}
