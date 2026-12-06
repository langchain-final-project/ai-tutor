// Display-only parsing. Values and missing cells are never calculated or filled.
export type OcrTableCell = { text: string; header: boolean; rowSpan: number; colSpan: number; scope?: "row" | "col" | "rowgroup" | "colgroup" };
export type OcrTable = { rows: OcrTableCell[][]; columns: number; caption?: string };
export type OcrTableBlock = { kind: "text"; text: string } | { kind: "table"; table: OcrTable };
const MAX_ROWS = 200, MAX_COLUMNS = 40, MAX_CELLS = 2000;

function cell(text: string, header = false): OcrTableCell {
  return { text: text.trim(), header, rowSpan: 1, colSpan: 1, ...(header ? { scope: "col" as const } : {}) };
}

function validateTable(rows: OcrTableCell[][], caption?: string): OcrTable | null {
  if (!rows.length || rows.length > MAX_ROWS || rows.flat().length > MAX_CELLS) return null;
  const grid: boolean[][] = Array.from({ length: rows.length }, () => []);
  let columns = 0;
  for (let r = 0; r < rows.length; r++) {
    let c = 0;
    for (const entry of rows[r]) {
      while (grid[r][c]) c++;
      if (!Number.isInteger(entry.rowSpan) || !Number.isInteger(entry.colSpan) || entry.rowSpan < 1 || entry.colSpan < 1
        || r + entry.rowSpan > rows.length || c + entry.colSpan > MAX_COLUMNS) return null;
      for (let rr = r; rr < r + entry.rowSpan; rr++) for (let cc = c; cc < c + entry.colSpan; cc++) {
        if (grid[rr][cc]) return null;
        grid[rr][cc] = true;
      }
      c += entry.colSpan;
      columns = Math.max(columns, c);
    }
  }
  if (!columns || grid.some((row) => Array.from({ length: columns }, (_, c) => row[c]).some((value) => !value))) return null;
  return { rows, columns, ...(caption ? { caption } : {}) };
}

function decodeEntities(text: string): string {
  const named: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: "\u00a0" };
  return text.replace(/&(#x[\da-f]+|#\d+|amp|lt|gt|quot|apos|nbsp);/gi, (entity, code: string) => {
    if (!code.startsWith("#")) return named[code.toLowerCase()] ?? entity;
    const value = code[1].toLowerCase() === "x" ? parseInt(code.slice(2), 16) : Number(code.slice(1));
    return value > 0 && value <= 0x10ffff && !(value >= 0xd800 && value <= 0xdfff) ? String.fromCodePoint(value) : entity;
  });
}

function htmlTable(source: string): OcrTable | null {
  const rows: OcrTableCell[][] = [];
  let row: OcrTableCell[] | null = null, entry: OcrTableCell | null = null;
  let caption = "", inCaption = false, inHead = false, depth = 0;
  const span = (tag: string, name: string): number => {
    const match = new RegExp(`\\b${name}\\s*=\\s*(?:"([^"]*)"|'([^']*)'|([^\\s>]+))`, "i").exec(tag);
    if (!match) return 1;
    const value = match[1] ?? match[2] ?? match[3];
    return /^[1-9]\d{0,2}$/.test(value) ? Number(value) : NaN;
  };
  for (const token of source.match(/<!--[\s\S]*?-->|<[^>]*>|[^<]+|</g) ?? []) {
    if (token.startsWith("<!--")) continue;
    if (!token.startsWith("<")) {
      if (entry) entry.text += decodeEntities(token);
      else if (inCaption) caption += decodeEntities(token);
      else if (token.trim()) return null;
      continue;
    }
    const tag = /^<\s*(\/?)\s*([a-z][\w:-]*)\b/i.exec(token);
    if (!tag) return null;
    const closing = Boolean(tag[1]), name = tag[2].toLowerCase();
    if (["script", "style", "iframe", "object", "img", "svg", "math"].includes(name)) return null;
    if (name === "table") {
      depth += closing ? -1 : 1;
      if ((!closing && depth !== 1) || (closing && (depth !== 0 || row !== null || entry !== null))) return null;
    } else if (name === "tr") {
      if (closing) {
        if (!row || entry) return null;
        rows.push(row); row = null;
      } else { if (row) return null; row = []; }
    } else if (name === "td" || name === "th") {
      if (closing) {
        if (!row || !entry) return null;
        entry.text = entry.text.trim(); row.push(entry); entry = null;
      } else {
        if (!row || entry) return null;
        entry = { ...cell(""), header: name === "th", rowSpan: span(token, "rowspan"), colSpan: span(token, "colspan") };
        const scope = /\bscope\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/i.exec(token);
        const value = scope?.[1] ?? scope?.[2] ?? scope?.[3];
        if (value === "row" || value === "col" || value === "rowgroup" || value === "colgroup") entry.scope = value;
        else if (entry.header && inHead) entry.scope = "col";
      }
    } else if (name === "caption") inCaption = !closing;
    else if (name === "thead") inHead = !closing;
    else if (entry && name === "br" && !closing) entry.text += "\n";
    else if (entry && (name === "sup" || name === "sub")) entry.text += closing ? "}" : name === "sup" ? "^{" : "_{";
    else if (!["thead", "tbody", "tfoot", "colgroup", "col", "span", "p", "b", "i", "em", "strong", "br", "sup", "sub"].includes(name)) return null;
  }
  return depth === 0 && !row && !entry ? validateTable(rows, caption.trim()) : null;
}

// A pipe within escaped text, inline code or a delimited formula is not a cell boundary.
function pipeRow(line: string): string[] | null {
  const cells: string[] = [];
  let value = "", math = "", code = false, separated = false;
  const input = line.trim();
  for (let i = 0; i < input.length; i++) {
    const char = input[i];
    if (char === "\\" && input[i + 1]) {
      const pair = input.slice(i, i + 2);
      if (pair === "\\|" && !math && !code) value += "|";
      else {
        value += pair;
        if (!code && !math && (pair === "\\(" || pair === "\\[")) math = pair === "\\(" ? "\\)" : "\\]";
        else if (pair === math) math = "";
      }
      i++; continue;
    }
    if (char === "`" && !math) code = !code;
    if (char === "$" && !code) {
      const delimiter = input[i + 1] === "$" ? "$$" : "$";
      if (!math) math = delimiter; else if (math === delimiter) math = "";
      value += delimiter; i += delimiter.length - 1; continue;
    }
    if (char === "|" && !math && !code) { cells.push(value.trim()); value = ""; separated = true; }
    else value += char;
  }
  if (!separated || math || code) return null;
  cells.push(value.trim());
  if (input.startsWith("|")) cells.shift();
  if (input.endsWith("|") && !/\\\|$/.test(input)) cells.pop();
  return cells.length >= 1 && cells.length <= MAX_COLUMNS ? cells : null;
}

function separator(row: string[] | null): boolean {
  return Boolean(row?.length && row.every((value) => /^:?-{3,}:?$/.test(value)));
}

function markdownBlocks(source: string, allowBareRows: boolean): OcrTableBlock[] {
  const lines = source.split(/\r?\n/), blocks: OcrTableBlock[] = [];
  let pending: string[] = [];
  function flush() { if (pending.join("\n").trim()) blocks.push({ kind: "text", text: pending.join("\n") }); pending = []; }
  for (let i = 0; i < lines.length;) {
    const header = pipeRow(lines[i]), divider = pipeRow(lines[i + 1] ?? "");
    const hasDivider = Boolean(header && divider?.length === header.length && separator(divider));
    if (!header || separator(header) || (!hasDivider && !allowBareRows)) { pending.push(lines[i++]); continue; }
    const rows = [header.map((value) => cell(value, hasDivider))];
    let end = i + (hasDivider ? 2 : 1), brokenRow = false;
    while (end < lines.length) {
      const next = pipeRow(lines[end]);
      if (!next) {
        if (lines[end].trim().startsWith("|")) { brokenRow = true; end++; }
        break;
      }
      if (separator(next)) break;
      if (separator(pipeRow(lines[end + 1] ?? ""))) break; // A following table starts here.
      rows.push(next.map((value) => cell(value))); end++;
    }
    const table = !brokenRow && (hasDivider || rows.length >= 2) ? validateTable(rows) : null;
    if (!table) { pending.push(...lines.slice(i, end)); i = end; continue; }
    flush(); blocks.push({ kind: "table", table }); i = end;
  }
  flush();
  return blocks;
}

export function parseOcrTables(source: string, allowBareRows = false): OcrTableBlock[] {
  if (source.length > 60000) return [{ kind: "text", text: source }];
  const fenced = /^\s*```(?:markdown|md|html)?\s*\r?\n([\s\S]*?)\r?\n```\s*$/i.exec(source);
  const text = fenced?.[1] ?? source, blocks: OcrTableBlock[] = [];
  let cursor = 0;
  for (const match of text.matchAll(/<table\b[^>]*>[\s\S]*?<\/table\s*>/gi)) {
    blocks.push(...markdownBlocks(text.slice(cursor, match.index), allowBareRows));
    const table = htmlTable(match[0]);
    blocks.push(table ? { kind: "table", table } : { kind: "text", text: match[0] });
    cursor = match.index + match[0].length;
  }
  blocks.push(...markdownBlocks(text.slice(cursor), allowBareRows));
  return blocks;
}
