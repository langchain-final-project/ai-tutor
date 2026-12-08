import katex from 'katex';
import { displayLatexSpacing, splitLooseLatex } from './learning-loose-latex';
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
