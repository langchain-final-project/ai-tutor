import { convertAsciiMathToLatex } from "mathlive/ssr";
import { displayLatexSpacing, splitLooseLatex } from "./learning-loose-latex.ts";

type MathPart = { kind: "text"; text: string } |
  { kind: "math"; latex: string; displayMode: boolean };

function explicitFractions(expression: string): string {
  // MathLive leaves x/2 and sqrt(2)/3 as slashes unless both operands are
  // grouped. Find complete operands, including powers, without evaluating them.
  const tokens = expression.match(/\d+(?:\.\d+)?|sqrt|sin|cos|tan|log|ln|[A-Za-zα-ωΑ-Ω]|[^\s]/g) ?? [];
  const functions = /^(sqrt|sin|cos|tan|log|ln)$/;
  // Resolve inner divisions before the containing fraction consumes its operands.
  for (let index = 0; index < tokens.length; index++) {
    if (tokens[index] !== "(" && tokens[index] !== "[") continue;
    let end = index, depth = 1;
    while (++end < tokens.length && depth) {
      if (tokens[end] === "(" || tokens[end] === "[") depth++;
      if (tokens[end] === ")" || tokens[end] === "]") depth--;
      if (!depth) break;
    }
    if (depth) continue;
    const content = explicitFractions(tokens.slice(index + 1, end).join(""));
    tokens.splice(index, end - index + 1, tokens[index] + content + tokens[end]);
  }
  function leftAtom(end: number): number {
    let start = end;
    if ((tokens[end]?.startsWith("(") && functions.test(tokens[start - 1] ?? "")) || tokens[start - 1] === "√") start--;
    if (tokens[start - 1] === "^") start = leftAtom(start - 2);
    return start;
  }
  function rightAtom(start: number): number {
    let end = start;
    if (tokens[end] === "+" || tokens[end] === "-") end++;
    if (tokens[end] === "√") end++;
    if (functions.test(tokens[end] ?? "") && tokens[end + 1]?.startsWith("(")) end++;
    if (tokens[end + 1] === "^") end = rightAtom(end + 2);
    return end;
  }
  function ungroup(value: string): string {
    if (!value.startsWith("(") || !value.endsWith(")")) return value;
    let depth = 0;
    for (let index = 0; index < value.length - 1; index++) {
      if (value[index] === "(") depth++;
      if (value[index] === ")") depth--;
      if (!depth) return value;
    }
    return value.slice(1, -1);
  }
  for (let index = 0; index < tokens.length; index++) {
    if (tokens[index] !== "/" || index === 0 || index === tokens.length - 1) continue;
    const left = leftAtom(index - 1), right = rightAtom(index + 1);
    if (left < 0 || right >= tokens.length) continue;
    const numerator = tokens.slice(left, index).join("");
    const denominator = tokens.slice(index + 1, right + 1).join("");
    tokens.splice(left, right - left + 1, `(${ungroup(numerator)})/(${ungroup(denominator)})`);
    index = left;
  }
  return tokens.join("");
}

function asLatex(expression: string): string {
  // Existing LaTeX is already typeset data. Never interpret it as ASCII math.
  if (expression.includes("\\") || expression.length > 6000) return expression;
  return convertAsciiMathToLatex(explicitFractions(expression.replace(/\*\*/g, "^").replace(/²/g, "^2").replace(/³/g, "^3")));
}

function balanced(expression: string): boolean {
  const stack: string[] = [];
  const opening: Record<string, string> = { ")": "(", "]": "[", "}": "{" };
  for (const char of expression) {
    if ("([{".includes(char)) stack.push(char);
    else if (opening[char] && stack.pop() !== opening[char]) return false;
  }
  return stack.length === 0;
}

function plainParts(text: string): MathPart[] {
  const parts: MathPart[] = [];
  // Sentence periods separate assignments ("r=12. h=24"). A decimal point
  // stays with its digits, and URLs must still be skipped in one piece.
  const candidates = /https?:\/\/[^\s]+|[A-Za-z0-9α-ωΑ-Ω√(+\-|](?:[A-Za-z0-9α-ωΑ-Ω\t ()+\-*/=<>!^_%{}\[\]|×÷·≤≥≠²³√]|\.(?=\d))*/g;
  let cursor = 0;
  for (const match of text.matchAll(candidates)) {
    const raw = match[0];
    const expression = raw.trimEnd();
    const words = expression.match(/[A-Za-z]{2,}/g) ?? [];
    const formula = !raw.startsWith("http") && expression.length <= 6000 &&
      !/^\d{4}-\d{1,2}-\d{1,2}$/.test(expression) &&
      words.every(word => /^(sqrt|sin|cos|tan|log|ln|pi|theta)$/.test(word)) &&
      balanced(expression) &&
      (/[*/^_=<>≤≥≠×÷√²³]/.test(expression) || /[\w)]\s*[+\-]\s*[\w(]/.test(expression));
    if (!formula) continue;
    try {
      const latex = asLatex(expression);
      if (match.index > cursor) parts.push({ kind: "text", text: text.slice(cursor, match.index) });
      parts.push({ kind: "math", latex, displayMode: false });
      cursor = match.index + expression.length;
    } catch {
      // An unsupported expression stays visible as text, without changing input.
    }
  }
  if (cursor < text.length) parts.push({ kind: "text", text: text.slice(cursor) });
  return parts;
}

export function mathDisplayParts(text: string): MathPart[] {
  const parts: MathPart[] = [];
  const delimited = /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$[^$\n]+\$|\\begin\{(?:aligned|align\*?|equation\*?|gathered|gather\*?|cases|[bpvBV]?matrix|array)\}[\s\S]*?\\end\{(?:aligned|align\*?|equation\*?|gathered|gather\*?|cases|[bpvBV]?matrix|array)\})/g;
  for (const part of text.split(delimited)) {
    if (!part) continue;
    const environment = /^\\begin\{(aligned|align\*?|equation\*?|gathered|gather\*?|cases|[bpvBV]?matrix|array)\}/.exec(part);
    if (environment && part.endsWith('\\end{'+environment[1]+'}')) {
      parts.push({kind:'math',latex:part,displayMode:true});
      continue;
    }
    const pair = [["$$", "$$"], ["\\[", "\\]"], ["\\(", "\\)"], ["$", "$"]]
      .find(([start,end]) => part.startsWith(start) && part.endsWith(end) && part.length > start.length + end.length);
    const delimiter = pair?.[0].length ?? 0;
    if (delimiter) {
      const expression = part.slice(delimiter, -delimiter);
      try {
        parts.push({ kind: "math", latex: asLatex(expression), displayMode: part.startsWith("$$") || part.startsWith("\\[") });
      } catch {
        parts.push({ kind: "math", latex: expression, displayMode: false });
      }
      continue;
    }
    for (const piece of splitLooseLatex(part, true)) {
      if (piece.kind === "math") {
        parts.push({ kind: "math", latex: asLatex(piece.latex), displayMode: false });
      } else {
        parts.push(...plainParts(displayLatexSpacing(piece.text)));
      }
    }
  }
  return parts;
}
