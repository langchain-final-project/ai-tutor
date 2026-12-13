import { memo } from "react";
import { ReadableContent } from './ReadableContent';

export const TutorText = memo(function TutorText({ text, generated = false, inline = false }: { text: string; generated?: boolean; inline?: boolean }) {
  return <ReadableContent text={text} generated={generated} inline={inline} className="tutor-message" />;
});
