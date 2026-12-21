import { memo, type ChangeEvent, type InputHTMLAttributes } from "react";
import { ReadableContent } from "./ReadableContent";
import "../tutor-math-field.css";

type Props = Pick<InputHTMLAttributes<HTMLInputElement>,
  "id" | "required" | "autoComplete" | "disabled" | "aria-invalid" | "aria-describedby" | "maxLength" | "placeholder"> & {
  label: string;
  className?: string;
  inputClassName?: string;
  rows?: number;
  value: string;
  onValueChange: (text: string) => void;
};

const Preview = memo(function Preview({ value, className }: { value: string; className: string }) {
  return <ReadableContent inline mathPreview className={`${className} q-math-preview`} text={value} />;
});

// 한글 조합 중에도 입력창을 유지하고 저장·제출에는 입력 원문만 사용
export function TutorMathField({ label, className = "", inputClassName = "q-input", rows, value, onValueChange, ...attrs }: Props) {
  const field = {
    ...attrs, className: inputClassName, "aria-label": label, value,
    onChange: (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => onValueChange(event.target.value),
  };
  return <label className={`q-math-field ${className}`.trim()}>
    {value && <Preview value={value} className={inputClassName} />}
    {rows ? <textarea {...field} rows={rows} /> : <input {...field} />}
  </label>;
}
