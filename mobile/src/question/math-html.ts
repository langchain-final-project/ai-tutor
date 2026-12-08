import katex from 'katex';
import { displayLatexSpacing, splitLooseLatex } from './loose-latex.ts';
export const escapeHtml = (s: string) => s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
export function mathContent(text: string) {
  const expression = /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$[^$\n]+\$)/g;
  return text.split(expression).map(part => {
    const size = part.startsWith('$$') || part.startsWith('\\[') || part.startsWith('\\(') ? 2 : part.startsWith('$') ? 1 : 0;
    if (!size) {
      return splitLooseLatex(part).map(piece => piece.kind === 'math'
        ? katex.renderToString(piece.latex, { throwOnError: false, trust: false, strict: 'ignore', output: 'htmlAndMathml', maxSize: 20 })
        : escapeHtml(displayLatexSpacing(piece.text)).replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>').replace(/\n/g, '<br>')).join('');
    }
    return katex.renderToString(part.slice(size, -size), { throwOnError: false, trust: false, strict: 'ignore', displayMode: part.startsWith('$$') || part.startsWith('\\['), output: 'htmlAndMathml', maxSize: 20 });
  }).join('');
}
export function mathHtml(text: string, css: string) {
  return `<!doctype html><html lang="ko"><head><meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; font-src data:; script-src 'unsafe-inline'; img-src data:;"><style>${css}html,body{margin:0;padding:0;background:transparent;color:#182C50;font:15px/1.9 sans-serif;overflow-wrap:anywhere}#content{padding:3px 1px 8px}.katex{font-size:1.12em}.katex-display{margin:.5em 0;overflow-x:auto;overflow-y:hidden;text-align:left}.katex-display>.katex{text-align:left}</style></head><body><div id="content">${mathContent(text)}</div><script>function size(){window.ReactNativeWebView.postMessage(String(Math.ceil(document.getElementById('content').getBoundingClientRect().height)));}new ResizeObserver(size).observe(document.getElementById('content'));document.fonts.ready.then(size);size();</script></body></html>`;
}
