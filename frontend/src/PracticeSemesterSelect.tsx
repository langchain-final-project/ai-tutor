import { StudentIcon } from "./StudentIcon";
import { isPracticeSemester,practiceSemesters,type PracticeSemester } from "./practice-navigation";
export function PracticeSemesterSelect({value,onChange}:{value:PracticeSemester;onChange(value:PracticeSemester):void}) {
  return <label className="practice-semester-control"><span className="practice-sr-only">학기 선택</span>
    <select value={value} aria-label="학기 선택" onChange={event=>{if(isPracticeSemester(event.target.value))onChange(event.target.value);}}>
      {practiceSemesters.map(semester=><option value={semester.id} key={semester.id}>{semester.label}</option>)}
    </select><StudentIcon name="chevron"/>
  </label>;
}
