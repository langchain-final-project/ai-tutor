import { mathContent } from './web-learning-math';
import 'katex/dist/katex.min.css';
export function LearningMath({text}:{text:string}) {
  return <div className="learning-math" dangerouslySetInnerHTML={{__html:mathContent(text)}}/>;
}
