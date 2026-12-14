import { readableContent, readablePlainText } from '../../../frontend/src/content-display.ts';
export { readablePlainText };
// Parse steps independently so list numbers and unmatched delimiters never become part of another formula.
export type MathSource = string | readonly string[];
export function accessibleMathText(source: MathSource) {
  return typeof source === 'string' ? readablePlainText(source)
    : source.map((step, index) => `${index + 1}단계  ${readablePlainText(step)}`).join('\n');
}
export const escapeHtml = (s: string) => s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
export function mathContent(text: MathSource) {
  if (typeof text === 'string') return readableContent(text, true);
  return `<ol class="readable-list">${text.map(step => `<li>${readableContent(step, true)}</li>`).join('')}</ol>`;
}
export function mathHtml(text: MathSource, css: string, editableTables = false) {
  const editScript = editableTables ? `document.addEventListener('click',function(event){var target=event.target;var cell=target instanceof Element?target.closest('td,th'):null;if(!cell||!cell.closest('.readable-table'))return;window.ReactNativeWebView.postMessage(JSON.stringify({type:'table-cell',row:cell.parentElement.rowIndex,column:cell.cellIndex}));});` : '';
  return `<!doctype html><html lang="ko"><head><meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; font-src data:; script-src 'unsafe-inline'; img-src data:;"><style>${css}html,body{margin:0;padding:0;background:transparent;color:#182C50;font:15px/1.9 sans-serif;overflow-wrap:anywhere}#content{padding:3px 1px 8px}.katex{font-size:1.12em}.katex-display{margin:.5em 0;overflow-x:auto;overflow-y:hidden;text-align:left}.katex-display>.katex{text-align:left}.readable-list{margin:.45em 0;padding-inline-start:1.8em}.readable-list li{padding:.15em 0}.readable-labelled-item{list-style:none}.readable-list-label{margin-right:.5em}.readable-table-scroll{max-width:100%;overflow-x:auto;margin:.6em 0}.readable-table{border-collapse:collapse;font-size:.95em;text-align:center}.readable-table td,.readable-table th{border:1px solid #cdd5e0;padding:.4em .65em;min-width:2em;font-weight:normal;white-space:pre-wrap;word-break:keep-all}.readable-table th{background:#EFF3F9}.readable-table caption{text-align:left;padding:.35em 0}.readable-math-fallback{color:inherit;white-space:pre-wrap}</style></head><body><div id="content">${mathContent(text)}</div><script>function size(){window.ReactNativeWebView.postMessage(String(Math.ceil(document.getElementById('content').getBoundingClientRect().height)));}new ResizeObserver(size).observe(document.getElementById('content'));document.fonts.ready.then(size);size();${editScript}</script></body></html>`;
}
