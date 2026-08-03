import type { ReactNode } from "react";

// A horizontally scrolling container that keyboard-only users can reach and
// scroll. `tabIndex={0}` puts it in the tab order (the browser then scrolls it
// with the arrow keys), `role="region"` + `aria-label` give it an accessible
// name, and the shared `:focus-visible` outline in styles.css makes the focus
// state visible. Wide tables and other overflow-x containers render through
// this so the behavior stays consistent.
export function ScrollableRegion({
  className,
  label,
  children,
}: {
  className: string;
  label: string;
  children: ReactNode;
}): ReactNode {
  return (
    <div aria-label={label} className={`scroll-region ${className}`} role="region" tabIndex={0}>
      {children}
    </div>
  );
}
