// Small, dependency-free charts. Every mark carries a visible text label and value
// (identity is never color-alone) plus a hover tooltip.
import type { ReactNode } from "react";

export interface Segment {
  key: string;
  label: string;
  value: number;
  color: string;
  tooltip?: string;
}

function Tooltip({ children }: { children: ReactNode }) {
  return (
    <span className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-2 hidden -translate-x-1/2 whitespace-nowrap
      rounded-lg bg-ink px-2.5 py-1.5 text-xs text-bg shadow-lg group-hover:block group-focus-visible:block">
      {children}
    </span>
  );
}

/** Horizontal stacked bar (parts of a whole) with a legend that doubles as the data table. */
export function StackedBar({ segments, total, emptyLabel = "No data yet" }:
  { segments: Segment[]; total?: number; emptyLabel?: string }) {
  const sum = total ?? segments.reduce((a, s) => a + s.value, 0);
  const visible = segments.filter((s) => s.value > 0);
  return (
    <div>
      <div className="flex h-3 w-full gap-[2px] overflow-visible rounded-full bg-surface-2" role="img"
        aria-label={segments.map((s) => `${s.label}: ${s.value}`).join(", ")}>
        {sum > 0 ? visible.map((s, i) => (
          <span
            key={s.key}
            tabIndex={0}
            className={`group relative h-full outline-none ${i === 0 ? "rounded-l-full" : ""} ${
              i === visible.length - 1 ? "rounded-r-full" : ""}`}
            style={{ width: `${(s.value / sum) * 100}%`, background: s.color }}
          >
            <Tooltip>{s.tooltip ?? `${s.label}: ${s.value}`}</Tooltip>
          </span>
        )) : <span className="sr-only">{emptyLabel}</span>}
      </div>
      <ul className="mt-4 grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-4">
        {segments.map((s) => (
          <li key={s.key} className="flex items-center justify-between gap-2 text-sm">
            <span className="flex items-center gap-2 text-ink-2">
              <span className="h-2.5 w-2.5 rounded-sm" style={{ background: s.color }} aria-hidden />
              {s.label}
            </span>
            <span className="tabular font-medium">{s.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Labeled horizontal bars for magnitude comparison across a few categories. */
export function BarList({ items, max, format = (v) => String(v) }:
  { items: Segment[]; max?: number; format?: (v: number) => string }) {
  const top = max ?? Math.max(1, ...items.map((i) => i.value));
  return (
    <ul className="space-y-3">
      {items.map((item) => (
        <li key={item.key}>
          <div className="mb-1 flex items-baseline justify-between text-sm">
            <span className="text-ink-2">{item.label}</span>
            <span className="tabular font-medium">{format(item.value)}</span>
          </div>
          <div className="h-2 w-full rounded-full bg-surface-2">
            <span
              tabIndex={0}
              className="group relative block h-full rounded-full outline-none"
              style={{ width: `${Math.max(item.value > 0 ? 2 : 0, (item.value / top) * 100)}%`, background: item.color }}
            >
              <Tooltip>{item.tooltip ?? `${item.label}: ${format(item.value)}`}</Tooltip>
            </span>
          </div>
        </li>
      ))}
    </ul>
  );
}
