export type GradableQuestion = { id: string; question: string; choices: string[]; answer: string | number; points: number };
export type AnswerStatus = "correct" | "incorrect" | "unanswered";
type Fraction = { n: bigint; d: bigint };
type Polynomial = Fraction[];
const zero: Fraction = { n: 0n, d: 1n };
const one: Fraction = { n: 1n, d: 1n };
function fraction(n: bigint, d = 1n): Fraction {
  if (!d || n.toString().length > 200 || d.toString().length > 200) throw new Error("Invalid fraction");
  if (d < 0n) { n = -n; d = -d; }
  let a = n < 0n ? -n : n, b = d;
  while (b) { const next = a % b; a = b; b = next; }
  return { n: n / a, d: d / a };
}
function trim(p: Polynomial): Polynomial {
  while (p.length > 1 && p[p.length - 1].n === 0n) p.pop();
  return p;
}
function sum(a: Polynomial, b: Polynomial, sign = 1n): Polynomial {
  return trim(Array.from({ length: Math.max(a.length, b.length) }, (_, i) => {
    const x = a[i] ?? zero, y = b[i] ?? zero;
    return fraction(x.n * y.d + sign * y.n * x.d, x.d * y.d);
  }));
}
function product(a: Polynomial, b: Polynomial): Polynomial {
  if (a.length + b.length > 10) throw new Error("Degree limit");
  const result = Array.from({ length: a.length + b.length - 1 }, () => zero);
  a.forEach((x, i) => b.forEach((y, j) => {
    const z = result[i + j];
    result[i + j] = fraction(z.n * x.d * y.d + x.n * y.n * z.d, z.d * x.d * y.d);
  }));
  return trim(result);
}

// A bounded arithmetic parser: compare exact rational coefficients, never execute input.
function parse(text: string): Polynomial | null {
  if (!text || text.length > 180) return null;
  const tokens = text.match(/\d+(?:\.\d*)?|\.\d+|[x()+\-*/^]/g) ?? [];
  if (tokens.join("") !== text) return null;
  let i = 0;
  const atom = (): Polynomial => {
    const token = tokens[i++];
    if (token === "(") { const p = expression(); if (tokens[i++] !== ")") throw new Error("Parenthesis"); return p; }
    if (token === "x") return [zero, one];
    if (!token || !/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(token) || token.length > 40) throw new Error("Number");
    const [whole, decimal = ""] = token.split(".");
    return [fraction(BigInt((whole || "0") + decimal), 10n ** BigInt(decimal.length))];
  };
  const power = (): Polynomial => {
    let p = atom();
    if (tokens[i] === "^") {
      i++; const value = tokens[i++];
      if (!value || !/^\d$/.test(value) || Number(value) > 8) throw new Error("Exponent");
      if (value === "0" && p.length === 1 && p[0].n === 0n) throw new Error("Undefined power");
      const base = p; p = [one];
      for (let n = 0; n < Number(value); n++) p = product(p, base);
    }
    return p;
  };
  const unary = (): Polynomial => {
    if (tokens[i] === "+") { i++; return unary(); }
    if (tokens[i] === "-") { i++; return unary().map(v => fraction(-v.n, v.d)); }
    return power();
  };
  const term = (): Polynomial => {
    let p = unary();
    while (i < tokens.length) {
      const token = tokens[i];
      if (token === "*" || token === "/") {
        i++; const q = unary();
        if (token === "*") p = product(p, q);
        else {
          if (q.length !== 1 || q[0].n === 0n) throw new Error("Denominator");
          p = p.map(v => fraction(v.n * q[0].d, v.d * q[0].n));
        }
      } else if (token === "x" || token === "(") p = product(p, unary());
      else break;
    }
    return p;
  };
  const expression = (): Polynomial => {
    let p = term();
    while (tokens[i] === "+" || tokens[i] === "-") {
      const sign = tokens[i++] === "+" ? 1n : -1n;
      p = sum(p, term(), sign);
    }
    return p;
  };
  try { const p = trim(expression()); return i === tokens.length ? p : null; } catch { return null; }
}

function normalize(text: string): string {
  if (text.length > 500) return "";
  const superscripts = "⁰¹²³⁴⁵⁶⁷⁸⁹";
  // Do not fold arbitrary compatibility characters or join split digits.
  // In particular, plain NFKC reads a mixed number such as 1½ as 11/2.
  let value = text.trim().replace(/[！-～]/g, c => String.fromCharCode(c.charCodeAt(0) - 0xfee0))
    .replace(/㎠/g, "cm²").replace(/㎤/g, "cm³").replace(/㎝/g, "cm")
    .replace(/[⁰¹²³⁴⁵⁶⁷⁸⁹]+/g, s => "^" + [...s].map(c => superscripts.indexOf(c)).join(""))
    .replace(/^(?:\$\$([\s\S]+)\$\$|\$([^$]+)\$|\\\((.+)\\\)|\\\[(.+)\\\])$/, "$1$2$3$4")
    .replace(/\\(?:left|right|displaystyle|textstyle)(?![a-zA-Z])|\\[,;!: ]/g, " ")
    .replace(/\\(?:cdot|times|ast)(?![a-zA-Z])|[×·∙⋅∗]/g, "*")
    .replace(/\\div(?![a-zA-Z])|[÷⁄∕]/g, "/").replace(/\*\*/g, "^")
    .replace(/[−‒–—﹣]/g, "-")
    .replace(/\\(?:text|mathrm)\s*\{\s*(cm|m|kg|g|원|명|개|회|점|시간|도)\s*\}/g, "$1")
    .replace(/\^\s*(?:\{\s*\\circ\s*\}|\\circ\b)|\\degree\b/g, "°")
    .replace(/\^\s*\{\s*(\d+)\s*\}/g, "^$1");
  if (/[\d.]\s*([¼½¾⅐-⅞]|\\[dt]?frac)|[¼½¾⅐-⅞]\s*[\d.¼½¾⅐-⅞]/.test(value)) return "";
  value = value.replace(/[¼½¾⅐-⅞]/g, c => "(" + c.normalize("NFKC").replace("⁄", "/") + ")");
  for (let depth = 0; depth < 8; depth++) {
    const next = value.replace(/\\[dt]?frac\s*(?:\{([^{}]+)\}|([0-9x]))\s*(?:\{([^{}]+)\}|([0-9x]))/g,
      (_, a, b, c, d) => "((" + (a ?? b) + ")/(" + (c ?? d) + "))");
    if (value === next) break;
    value = next;
  }
  if (/[\d.]\s+[\d.]/.test(value)) return "";
  return value.replace(/\s/g, "").replace(/(?<![\d.,])\d{1,3}(?:,\d{3})+(?![\d,])/g, group => group.replaceAll(",", ""));
}
function unitFor(question: string): string | null {
  const unit = question.match(/(?:답의\s*)?단위\s*[:：]\s*([^\s,.)]+)/)?.[1];
  if (unit) return canonicalUnit(normalize(unit));
  if (/학생\s*수|여학생\s*수/.test(question)) return "명";
  if (/개수/.test(question)) return "개";
  return null;
}
function canonicalUnit(unit: string) {
  return unit === "도" ? "°" : unit.replace(/([a-z]+)([23])$/, "$1^$2");
}
export function equivalentShortAnswer(input: string, expected: string | number, question = ""): boolean {
  let text = normalize(input);
  const suffix = text.match(/(?:cm(?:\^?[23])?|m(?:\^?[23])?|kg|g|원|명|개|회|점|시간|도|°)$/)?.[0];
  if (suffix) {
    if (canonicalUnit(suffix) !== unitFor(question)) return false;
    text = text.slice(0, -suffix.length);
  }
  const a = parse(text), b = parse(normalize(String(expected)));
  return !!a && !!b && a.length === b.length && a.every((v, i) => v.n === b[i].n && v.d === b[i].d);
}
export function answerStatus(question: GradableQuestion, value = ""): AnswerStatus {
  if (!value.trim()) return "unanswered";
  const correct = question.choices.length ? value === String(question.answer) : equivalentShortAnswer(value, question.answer, question.question);
  return correct ? "correct" : "incorrect";
}
export function gradeExam(questions: GradableQuestion[], answers: Record<string, string>) {
  const statuses: Record<string, AnswerStatus> = {};
  let correct = 0, incorrect = 0, unanswered = 0, score = 0;
  for (const q of questions) {
    const status = answerStatus(q, answers[q.id]); statuses[q.id] = status;
    if (status === "correct") { correct++; score += q.points; }
    else if (status === "incorrect") incorrect++;
    else unanswered++;
  }
  return { statuses, correct, incorrect, unanswered, score, total: questions.reduce((s, q) => s + q.points, 0) };
}
