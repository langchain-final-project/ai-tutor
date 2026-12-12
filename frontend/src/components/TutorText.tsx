import { memo } from "react";
import { MathFormula } from "./MathFormula";
import { mathDisplayParts } from "../math-display";

export const TutorText = memo(function TutorText({ text, generated = false, inline = false }: { text: string; generated?: boolean; inline?: boolean }) {
  const display = generated ? text.replace(/\\{2,}([()])/g, "\\$1") : text;
  const Tag = inline ? "span" : "div";
  return <Tag className="tutor-message">{mathDisplayParts(display).map((part, index) =>
    part.kind === "math" ? <MathFormula key={index} latex={part.latex} /> : <span key={index}>{part.text}</span>,
  )}</Tag>;
});
