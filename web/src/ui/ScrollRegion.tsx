import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

/** A box that scrolls sideways when its table is wider than the screen. Only while it does, it is a named region in the
 *  tab order, so a keyboard user can scroll it with the arrow keys; at full width it adds no tab stop. */
export function ScrollRegion({ label, className, children }: { label: string; className?: string; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [scrolls, setScrolls] = useState(false);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return undefined;
    const check = () => setScrolls(el.scrollWidth > el.clientWidth + 1);
    check();
    const ro = new ResizeObserver(check);
    ro.observe(el);
    if (el.firstElementChild) ro.observe(el.firstElementChild);
    return () => ro.disconnect();
  }, []);

  return (
    <div ref={box} className={`scroll-x${className ? ` ${className}` : ""}`}
      {...(scrolls ? { role: "region", "aria-label": label, tabIndex: 0 } : {})}>
      {children}
    </div>
  );
}
