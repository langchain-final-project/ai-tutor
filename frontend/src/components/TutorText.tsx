import { ReadableContent } from './ReadableContent';

export function TutorText({ text, generated = false, inline = false }: { text: string; generated?: boolean; inline?: boolean }) {
  return <ReadableContent text={text} generated={generated} inline={inline} className="tutor-message" />;
}
