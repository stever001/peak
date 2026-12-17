"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";

/**
 * Phase 235: persistent contextual navigation for one piece of work (here, an engagement).
 *
 * Generic on purpose: it knows nothing of Peak's routes, terms or rules. The caller supplies the
 * context it shows, the sections (with an optional count of unfinished items) and the quick
 * actions. Navigation never depends on whether any activity is complete.
 */
export type ContextNavSection = {
  key: string;
  label: string;
  href: string;
  /** Extra path prefixes that also select this section; ``href`` itself matches exactly or as a prefix. */
  match?: string[];
  /** When true, ``href`` matches only exactly (e.g. an overview whose path prefixes every other section). */
  exact?: boolean;
  /** Unfinished items in this section, shown as a badge when above zero. */
  unfinished?: number;
};

export type ContextNavAction = { label: string; href: string };

function matchLength(pathname: string, s: ContextNavSection): number {
  if (pathname === s.href) return s.href.length;
  const prefixes = [...(s.exact ? [] : [s.href]), ...(s.match ?? [])];
  return Math.max(0, ...prefixes.filter((p) => pathname === p || pathname.startsWith(`${p}/`)).map((p) => p.length));
}

export function ContextNav({ label, context, title, sections, active, actions }: {
  /** Accessible name of the navigation landmark. */
  label: string;
  /** The parent of the work (e.g. the client) and the work itself, each optionally linked. */
  context?: { text: string; href?: string };
  title: { text: string; href?: string };
  sections: ContextNavSection[];
  /** The selected section when the path alone cannot tell (pages outside the context's own routes). */
  active?: string;
  actions?: ContextNavAction[];
}) {
  const pathname = usePathname();
  const selected = active ?? sections
    .map((s) => ({ key: s.key, n: matchLength(pathname, s) }))
    .filter((s) => s.n > 0)
    .sort((a, b) => b.n - a.n)[0]?.key;

  const tabs = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Keep the selected tab in view on narrow screens, without scrolling the page.
    const box = tabs.current;
    const el = box?.querySelector<HTMLElement>('[aria-current="page"]');
    if (box && el) box.scrollLeft = el.offsetLeft - (box.clientWidth - el.clientWidth) / 2;
  }, [selected]);

  const [open, setOpen] = useState(false);
  const menu = useRef<HTMLDivElement>(null);
  const [menuPath, setMenuPath] = useState(pathname);
  if (menuPath !== pathname) {
    // A navigation closes the menu.
    setMenuPath(pathname);
    setOpen(false);
  }
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !menu.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  const crumb = (part: { text: string; href?: string }, className: string) =>
    part.href ? <Link href={part.href} className={`${className} hover:underline`}>{part.text}</Link>
      : <span className={className}>{part.text}</span>;

  return (
    <nav aria-label={label}
         className="sticky top-16 z-[5] -mx-4 -mt-6 mb-6 border-b border-line bg-canvas/95 px-4 backdrop-blur md:top-0 md:-mx-8 md:-mt-10 md:mb-8 md:px-8">
      <div className="flex items-center justify-between gap-3 pt-2">
        <p className="min-w-0 truncate text-sm">
          {context && <>{crumb(context, "text-ink-muted")}<span aria-hidden="true" className="px-2 text-ink-muted">/</span></>}
          {crumb(title, "font-semibold text-brand")}
        </p>
        {actions && actions.length > 0 && (
          <div ref={menu} className="relative shrink-0">
            <button type="button" aria-expanded={open} aria-haspopup="true" onClick={() => setOpen((v) => !v)}
                    className="inline-flex min-h-10 items-center gap-1 rounded-peak border border-line bg-surface px-3 text-sm font-medium hover:border-brand">
              <span aria-hidden="true" className="text-lg leading-none">+</span> Quick actions
            </button>
            {open && (
              <ul className="absolute right-0 z-20 mt-1 w-60 overflow-hidden rounded-peak border border-line bg-surface py-1 shadow-lg">
                {actions.map((a) => (
                  <li key={a.label}>
                    <Link href={a.href} onClick={() => setOpen(false)}
                          className="flex min-h-touch items-center px-4 text-base hover:bg-canvas">
                      {a.label}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
      <div ref={tabs} className="relative -mx-4 flex overflow-x-auto px-2 [scrollbar-width:none] md:mx-0 md:px-0">
        {sections.map((s) => {
          const on = s.key === selected;
          return (
            <Link key={s.key} href={s.href} aria-current={on ? "page" : undefined}
                  className={`flex min-h-touch shrink-0 items-center gap-2 whitespace-nowrap border-b-4 px-3 text-sm font-medium ${
                    on ? "border-accent text-brand" : "border-transparent text-ink-muted hover:text-brand"}`}>
              {s.label}
              {!!s.unfinished && (
                <span className="rounded-full bg-highlight px-2 text-xs font-semibold text-ink">
                  {s.unfinished}<span className="sr-only"> unfinished</span>
                </span>
              )}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
