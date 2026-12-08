import type { TutorAnswerProps, TutorDrawing } from "../tutor-drawing";
import { TutorConstructionAnswer } from "./TutorConstructionAnswer";
import { TutorGraphAnswer } from "./TutorGraphAnswer";
import { TutorRadicalAnswer } from "./TutorRadicalAnswer";
import { TutorStatisticalInquiry } from "./TutorStatisticalInquiry";
import { TutorStatisticsAnswer } from "./TutorStatisticsAnswer";

type Props = TutorAnswerProps & { drawing: TutorDrawing };

export function TutorVisualAnswer({ drawing, ...props }: Props) {
  switch (drawing.kind) {
    case "statistics":
      return drawing.statistics ? <TutorStatisticsAnswer {...props} drawing={{ ...drawing, statistics: drawing.statistics }} /> : null;
    case "construction":
      return drawing.construction ? <TutorConstructionAnswer {...props} drawing={{ ...drawing, construction: drawing.construction }} /> : null;
    case "radical_position":
      return <TutorRadicalAnswer {...props} drawing={drawing} />;
    case "statistical_inquiry":
      return <TutorStatisticalInquiry {...props} givenGroups={drawing.inquiry_groups} />;
    default:
      return <TutorGraphAnswer {...props} drawing={drawing} />;
  }
}
