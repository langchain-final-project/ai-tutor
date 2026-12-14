import { escapeHtml, readableContent } from '../content-display';
import 'katex/dist/katex.min.css';
import '../readable-content.css';

type Props = {
  text: string;
  inline?: boolean;
  generated?: boolean;
  className?: string;
  mathPreview?: boolean;
};

export function ReadableContent({text,inline=false,generated=false,className='',mathPreview=false}:Props) {
  const html=readableContent(text,generated);
  // Keep a single ordinary text field for prose. Check the sanitized result so
  // the preview never needs a separate, potentially divergent LaTeX parser.
  if (mathPreview && !/class="(?:katex|readable-math-fallback)"/.test(html)
    && !(text.includes('\\') && html !== escapeHtml(text))) return null;
  const Tag=inline && !/<(?:table|ol|ul)\b/.test(html) ? 'span' : 'div';
  return <Tag className={`readable-content ${className}`.trim()} aria-hidden={mathPreview || undefined} dangerouslySetInnerHTML={{__html:html}} />;
}
