import type { ReactNode } from "react";

// A form/async error that screen readers announce as soon as it appears.
// `role="alert"` carries an implicit `aria-live="assertive"` + `aria-atomic`,
// so mounting this element — panels render it conditionally, `{error ? … : null}`
// — fires an immediate announcement, and changing its text re-announces. Keeps
// the existing `.form-error` styling; only the accessibility semantics are new.
export function FormError({ children }: { children: ReactNode }): ReactNode {
  return (
    <p className="form-error" role="alert">
      {children}
    </p>
  );
}
