import { useId, useState } from "react";
import type { InputHTMLAttributes } from "react";
import "./password-field.css";

type PasswordFieldProps = Omit<InputHTMLAttributes<HTMLInputElement>, "type"> & { label: string; textToggle?: boolean };

export function PasswordField({ label, id, textToggle = false, ...props }: PasswordFieldProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const [visible, setVisible] = useState(false);
  const action = visible ? "숨기기" : "보기";

  return (
    <div className="field">
      <label htmlFor={inputId}>{label}</label>
      <div className="password-input">
        <input {...props} id={inputId} type={visible ? "text" : "password"} />
        <button className="password-toggle" type="button" disabled={props.disabled}
          aria-label={`${label} ${action}`} aria-pressed={visible} aria-controls={inputId}
          title={`${label} ${action}`} onClick={() => setVisible((current) => !current)}>
          {textToggle ? action : <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" />
            <circle cx="12" cy="12" r="3" />
            {visible && <path d="m3 3 18 18" />}
          </svg>}
        </button>
      </div>
    </div>
  );
}
