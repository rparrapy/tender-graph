/** Charts as inline SVG and plain bars: one accent series, hairline grid, zero baseline, tabular figures. */
import type { ReactNode } from "react";

export function BarList({ items, format = (v) => String(v), label }: {
  items: { key: string; label: ReactNode; value: number }[]; format?: (v: number) => string; label: string;
}) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <ul aria-label={label} className="space-y-2">
      {items.map((i) => (
        <li key={i.key} className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-3 text-sm">
          <span className="truncate">{i.label}</span>
          <span className="fig text-xs text-muted">{format(i.value)}</span>
          <span className="col-span-2 mt-1 block h-1.5 rounded-r-[2px] bg-paper-2">
            <span className="block h-full rounded-r-[2px] bg-accent" style={{ width: `${(i.value / max) * 100}%` }} />
          </span>
        </li>
      ))}
    </ul>
  );
}

export function MonthlyBars({ data, label, height = 140 }: {
  data: { month: string; value: number; secondary?: number }[]; label: string; height?: number;
}) {
  if (!data.length) return null;
  const max = Math.max(1, ...data.map((d) => d.value));
  const stacked = data.some((d) => d.secondary !== undefined);
  const ticks = [0, 0.5, 1].map((f) => Math.round(max * f));
  const w = 100 / data.length;
  return (
    <figure aria-label={label}>
      <div className="flex gap-2">
        <div className="fig flex flex-col justify-between pb-5 text-right text-[0.68rem] text-muted" style={{ height }}>
          {[...ticks].reverse().map((t) => <span key={t}>{t}</span>)}
        </div>
        <div className="min-w-0 flex-1">
          <svg viewBox={`0 0 100 ${height - 20}`} preserveAspectRatio="none" className="w-full" style={{ height: height - 20 }} role="img"
            aria-label={`${label}: ${data.map((d) => `${d.month} ${d.value}`).join(", ")}`}>
            {ticks.map((t) => {
              const y = (height - 20) * (1 - t / max);
              return <line key={t} x1="0" x2="100" y1={y} y2={y} stroke="var(--color-rule)" strokeWidth="1" vectorEffect="non-scaling-stroke" />;
            })}
            {data.map((d, i) => {
              const h = ((height - 20) * d.value) / max;
              const s = d.secondary ? ((height - 20) * d.secondary) / max : 0;
              return (
                <g key={d.month}>
                  <rect x={i * w + w * 0.15} width={w * 0.7} y={height - 20 - h} height={h} fill={stacked ? "var(--color-rule-2)" : "var(--color-accent)"} />
                  {s > 0 && <rect x={i * w + w * 0.15} width={w * 0.7} y={height - 20 - s} height={s} fill="var(--color-accent-2)" />}
                  <title>{`${d.month}: ${d.value}${d.secondary !== undefined ? ` (${d.secondary} won)` : ""}`}</title>
                </g>
              );
            })}
          </svg>
          <div className="fig mt-1 flex justify-between text-[0.68rem] text-muted">
            <span>{data[0].month}</span>
            <span>{data[data.length - 1].month}</span>
          </div>
        </div>
      </div>
    </figure>
  );
}

/** Min–median–max range on a shared axis, for comparing price distributions in one currency. */
export function RangeRow({ label, stats, max, format }: {
  label: string; stats: { n: number; min?: number | null; median?: number | null; max?: number | null }; max: number;
  format: (v: number) => string;
}) {
  const pos = (v: number) => `${Math.min(100, (v / max) * 100)}%`;
  const has = stats.n > 0 && stats.min != null && stats.max != null && stats.median != null;
  return (
    <div className="grid grid-cols-[9rem_minmax(0,1fr)_8rem] items-center gap-3 text-xs">
      <span className="text-ink-2">{label} <span className="fig text-muted">n={stats.n}</span></span>
      <div className="relative h-4">
        <div className="absolute inset-x-0 top-1/2 h-px bg-rule" />
        {has && (
          <>
            <div className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-[2px] bg-accent/45" style={{ left: pos(stats.min!), width: `calc(${pos(stats.max!)} - ${pos(stats.min!)} + 2px)` }} />
            <div className="absolute top-0 h-4 w-0.5 bg-accent-2" style={{ left: pos(stats.median!) }} />
          </>
        )}
      </div>
      <span className="fig text-right text-ink-2">{has ? format(stats.median!) : "no data"}</span>
    </div>
  );
}
