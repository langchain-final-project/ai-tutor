import { ReadableContent } from './components/ReadableContent';
export function LearningMath({text, generated = false}:{text:string; generated?:boolean}) {
  return <ReadableContent text={text} generated={generated} className="learning-math" />;
}
