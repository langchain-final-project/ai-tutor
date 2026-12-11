import katex from 'katex';
import { mathDisplayParts } from './math-display';
export const escapeHtml = (s: string) => s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
export function mathContent(text: string) {
  return mathDisplayParts(text).map(part => part.kind === 'math'
    ? katex.renderToString(part.latex, { throwOnError: false, trust: false, strict: 'ignore', displayMode: part.displayMode, output: 'htmlAndMathml', maxSize: 20 })
    : escapeHtml(part.text).replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>').replace(/\n/g, '<br>')).join('');
}
