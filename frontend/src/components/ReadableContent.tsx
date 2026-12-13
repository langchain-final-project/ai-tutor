import { readableContent } from '../content-display';
import 'katex/dist/katex.min.css';
import '../readable-content.css';

export function ReadableContent({text,inline=false,generated=false,className=''}:{text:string;inline?:boolean;generated?:boolean;className?:string}) {
  const html=readableContent(text,generated);
  const Tag=inline && !/<(?:table|ol|ul)\b/.test(html) ? 'span' : 'div';
  return <Tag className={`readable-content ${className}`.trim()} dangerouslySetInnerHTML={{__html:html}} />;
}
