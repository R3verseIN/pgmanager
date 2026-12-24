import type { ReactNode } from "react";

import { fieldErrorClass, fieldHintClass, fieldLabelClass } from "../../lib/ui";

interface FieldProps {
  label: string;
  htmlFor: string;
  hint?: string | undefined;
  error?: string | null | undefined;
  children: ReactNode;
}

export default function Field({ label, htmlFor, hint, error, children }: FieldProps) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={htmlFor} className={fieldLabelClass}>
        {label}
      </label>
      {children}
      {error ? (
        <p className={fieldErrorClass} role="alert">
          {error}
        </p>
      ) : hint ? (
        <p className={fieldHintClass}>{hint}</p>
      ) : null}
    </div>
  );
}
