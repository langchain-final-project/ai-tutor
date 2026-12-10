import { MathFormula } from "./MathFormula";

export function TutorText({ text, generated = false, inline = false }: { text: string; generated?: boolean; inline?: boolean }) {
  const display = generated ? text.replace(/\\{2,}([()])/g, "\\$1") : text;
  const Tag = inline ? "span" : "div";
  return <Tag className="tutor-message">{display.split(/(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$[^$\n]+\$)/g).map((part, index) => {
    const delimiter = part.startsWith("$$") || part.startsWith("\\[") || part.startsWith("\\(") ? 2 : part.startsWith("$") ? 1 : 0;
    return delimiter ? <MathFormula key={index} latex={part.slice(delimiter, -delimiter)} /> : <span key={index}>{part}</span>;
  })}</Tag>;
}
