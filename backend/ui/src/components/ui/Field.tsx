import type { ReactNode } from "react";

import { fieldHintClass, fieldLabelClass } from "../../lib/ui";

interface FieldProps {
  label: string;
  htmlFor: string;
  hint?: string | undefined;
  children: ReactNode;
}

export default function Field({ label, htmlFor, hint, children }: FieldProps) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={htmlFor} className={fieldLabelClass}>
        {label}
      </label>
      {children}
      {hint ? <p className={fieldHintClass}>{hint}</p> : null}
    </div>
  );
}
