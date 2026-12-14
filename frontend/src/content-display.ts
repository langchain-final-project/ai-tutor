import katex from 'katex';
import { displayCommands, plainMathText } from './math-notation.ts';
export { plainMathText };
import { mathDisplayParts } from './math-display.ts';
import { reviewTextDisplayParts } from './utils/reviewDisplay.ts';
import { parseOcrTables } from './utils/ocrTables.ts';
import type { OcrTable } from './utils/ocrTables';
import { createLatexListFormatter } from './utils/reviewLatex.ts';

export const escapeHtml = (text: string) => text.replace(/[&<>"']/g, char =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[char]!);

// A blanket <...> replacement would swallow inequalities like 2 < x < y > 4.
function stripHtml(text: string): string {
  return text.replace(/<br\s*\/?\s*>/gi, '\n')
    .replace(/<\/?(?:p|b|i|strong|em|span|div|u|sub|sup|img|script|style|ol|ul|li|table|thead|tbody|tr|td|th|caption)(?:\s[^<>]*)?\/?>/gi, '');
}

export function mathMarkup(latex: string, displayMode = false): { html: string; valid: boolean } {
  const displayed = latex.replace(/\u000crac/g,'\\frac')
    .replace(/\\(begin|end)\{align\*?\}/g,'\\$1{aligned}')
    .replace(/\\(begin|end)\{gather\*?\}/g,'\\$1{gathered}')
    .replace(/\\(?:begin|end)\{equation\*?\}/g,'');
  try {
    return {html:katex.renderToString(displayed, {
      throwOnError:true,trust:false,strict:'ignore',displayMode,output:'htmlAndMathml',maxSize:20,maxExpand:1000,
    }),valid:true};
  } catch {
    return {html:`<span class="readable-math-fallback">${escapeHtml(plainMathText(latex))}</span>`,valid:false};
  }
}

function inlineContent(text: string): string {
  const formatList = createLatexListFormatter();
  const displayed = formatList(text).replace(/\\setcounter\{[^{}]*\}\{\d+\}/g,'');
  // Bare textbook equations may start with a base before the first command.
  // Keep grouped powers and escaped braces together instead of splitting 6^{\square}.
  if (/(?:\^\{|\\[{}])/.test(displayed) && !/[가-힣$\r\n]|\\[()[\]]|\\begin\b/.test(displayed)
    && /^[a-zA-Z0-9α-ωΑ-Ω\s\\{}()[\]^_.,:;'"=+\-<>!|°×÷≤≥≠]+$/.test(displayed)) {
    const equation = mathMarkup(displayed);
    if (equation.valid) return equation.html;
  }
  return mathDisplayParts(displayed).map(part => part.kind === 'math'
    ? mathMarkup(part.latex,part.displayMode).html
    : escapeHtml(part.text.replace(/\\([%&#_{}$])/g,'$1')).replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>').replace(/\n/g,'<br>')).join('');
}

type Context = { tables: Set<string> };
function tableContent(table: OcrTable, context: Context): string {
  const key = JSON.stringify([table.caption?.trim() ?? '',table.rows.map(row => row.map(cell =>
    [cell.text.trim().replace(/\r\n/g,'\n'),cell.rowSpan,cell.colSpan]))]);
  if (context.tables.has(key)) return '';
  context.tables.add(key);
  const rows = table.rows.map(row => '<tr>'+row.map(cell => {
    const tag = cell.header ? 'th' : 'td';
    const scope = cell.header && cell.scope ? ` scope="${cell.scope}"` : '';
    return `<${tag}${scope} rowspan="${cell.rowSpan}" colspan="${cell.colSpan}">${inlineContent(cell.text)}</${tag}>`;
  }).join('')+'</tr>').join('');
  return '<div class="readable-table-scroll" role="region" aria-label="문제의 표" tabindex="0">'+
    '<table class="readable-table">'+(table.caption ? `<caption>${inlineContent(table.caption)}</caption>`:'')+
    `<tbody>${rows}</tbody></table></div>`;
}

const listBoundary = /\\(begin|end)\s*\{(enumerate|itemize|description)\}(?:\[[^\]\r\n]*\])?/g;
function listRanges(text: string) {
  const stack: {kind:string;start:number;body:number;options:string}[] = [];
  const ranges: {start:number;end:number;body:string;kind:string;options:string}[] = [];
  for (const match of text.matchAll(listBoundary)) {
    if (match[1] === 'begin') stack.push({kind:match[2],start:match.index,body:match.index+match[0].length,options:match[0]});
    else if (stack.at(-1)?.kind === match[2]) {
      const open = stack.pop()!;
      if (!stack.length) ranges.push({start:open.start,end:match.index+match[0].length,
        body:text.slice(open.body,match.index),kind:open.kind,options:open.options});
    }
  }
  return ranges;
}

function listContent(body: string, kind: string, options: string, context: Context, depth: number): string {
  const items: {start:number;body:number;label:string}[] = [];
  let nesting = 0;
  const tokens = /\\(begin|end)\s*\{(enumerate|itemize|description)\}(?:\[[^\]\r\n]*\])?|\\item(?![A-Za-z])(?:[ \t]*\[([^\]\r\n]*)\])?[ \t]*/g;
  for (const match of body.matchAll(tokens)) {
    if (match[1] === 'begin') nesting++;
    else if (match[1] === 'end') nesting--;
    else if (!nesting) items.push({start:match.index,body:match.index+match[0].length,label:match[3]?.trim() ?? ''});
  }
  if (!items.length) return inlineContent(body);
  const prefix = body.slice(0,items[0].start);
  const counter = /\\setcounter\{[^{}]*\}\{(\d{1,3})\}/.exec(prefix);
  const start = /\bstart\s*=\s*(\d{1,3})/.exec(options)?.[1] ?? (counter ? String(Number(counter[1])+1) : '1');
  const tag = kind === 'enumerate' ? 'ol' : 'ul';
  return inlineContent(prefix)+`<${tag} class="readable-list"${tag === 'ol' ? ` start="${start}"` : ''}>`+
    items.map((item,index) => `<li${item.label ? ' class="readable-labelled-item"' : ''}>`+
      (item.label ? `<span class="readable-list-label">${inlineContent(item.label)}</span>` : '')+
      content(body.slice(item.body,items[index+1]?.start ?? body.length).trim(),context,depth+1)+'</li>').join('')+`</${tag}>`;
}

function content(text: string, context: Context, depth: number): string {
  if (depth > 12 || text.length > 60000) return inlineContent(text);
  const ranges = listRanges(text);
  if (ranges.length) {
    let cursor=0,html='';
    for (const range of ranges) {
      html+=content(text.slice(cursor,range.start).trimEnd(),context,depth+1)+listContent(range.body,range.kind,range.options,context,depth);
      cursor=range.end;
    }
    return html+content(text.slice(cursor),context,depth+1);
  }
  return reviewTextDisplayParts(text).map(section => {
    if (section.kind !== 'table') return inlineContent(section.kind === 'math' ? section.latex : section.text);
    return parseOcrTables(section.text,true).map(block => block.kind === 'table'
      ? tableContent(block.table,context) : inlineContent(block.text)).join('');
  }).join('');
}

export function readableContent(text: string, generated = false): string {
  const display = displayCommands(generated && !/\\begin\s*\{/.test(text) ? text.replace(/\\{2,}([()])/g,'\\$1') : text);
  return content(display,{tables:new Set()},0);
}

export function readableTextPreview(text: string, limit = 80): string {
  return plainMathText(createLatexListFormatter()(stripHtml(text))).replace(/\s+/g,' ').trim().slice(0,limit);
}

// Native fallback and editing labels must not expose layout commands or HTML.
export function readablePlainText(source: string): string {
  const format = createLatexListFormatter();
  return parseOcrTables(source,true).map(block => block.kind === 'table'
    ? [block.table.caption ?? '', ...block.table.rows.map(row => row.map(entry => plainMathText(entry.text)).join(' | '))].filter(Boolean).join('\n')
    : plainMathText(format(stripHtml(block.text)))
  ).join('\n').trim();
}
