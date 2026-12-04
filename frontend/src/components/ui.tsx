import { useId, type ReactNode } from "react";
import { Link } from "react-router";

export function Panel({ title, actions, children, className = "", bodyClass = "p-4", id }: {
  title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; bodyClass?: string; id?: string;
}) {
  const auto = useId();
  const headingId = id ?? auto;
  return (
    <section className={`panel min-w-0 ${className}`} aria-labelledby={title ? headingId : undefined}>
      {title && (
        <header className="flex items-center justify-between gap-3 border-b border-rule px-4 py-2.5">
          <h2 id={headingId} className="text-[0.95rem] tracking-[-0.01em]">{title}</h2>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={bodyClass}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="label">{label}</div>
      <div className="fig mt-1 truncate text-[1.55rem] leading-tight text-ink">{value}</div>
      {note && <div className="mt-0.5 text-xs text-muted">{note}</div>}
    </div>
  );
}

export function Badge({ children, tone, title }: { children: ReactNode; tone?: "good" | "bad" | "warn"; title?: string }) {
  return <span title={title} className={`badge ${tone ? `badge-${tone}` : ""}`}>{children}</span>;
}

export function Skeleton({ rows = 4, className = "" }: { rows?: number; className?: string }) {
  return (
    <div className={`space-y-2 ${className}`} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton h-5" style={{ width: `${92 - (i % 3) * 14}%` }} />)}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-[var(--radius-input)] border border-dashed border-rule-2 px-4 py-6 text-sm">
      <p className="font-medium text-ink">{title}</p>
      {children && <div className="mt-1 text-muted">{children}</div>}
    </div>
  );
}

export function ErrorNote({ error, retry }: { error: unknown; retry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <div role="alert" className="rounded-[var(--radius-input)] border border-error/40 bg-error/5 px-4 py-3 text-sm">
      <p className="font-medium text-error">Could not load this data</p>
      <p className="mt-0.5 text-ink-2">{msg}</p>
      {retry && <button className="btn btn-sm mt-2" onClick={retry}>Try again</button>}
    </div>
  );
}

/** Renders the four states of a query: loading, error, empty and full. */
export function Query<T>({ q, empty, isEmpty, skeleton = 4, children }: {
  q: { data?: T; isPending: boolean; error: unknown; refetch: () => unknown };
  empty?: ReactNode; isEmpty?: (d: T) => boolean; skeleton?: number; children: (d: T) => ReactNode;
}) {
  if (q.isPending) return <Skeleton rows={skeleton} />;
  if (q.error) return <ErrorNote error={q.error} retry={() => q.refetch()} />;
  if (q.data === undefined) return null;
  if (isEmpty?.(q.data)) return <>{empty}</>;
  return <>{children(q.data)}</>;
}

export function Tabs<K extends string>({ tabs, value, onChange, label }: {
  tabs: { key: K; label: string; count?: number }[]; value: K; onChange: (k: K) => void; label: string;
}) {
  return (
    <div role="tablist" aria-label={label} className="flex gap-1 overflow-x-auto border-b border-rule">
      {tabs.map((t) => (
        <button key={t.key} role="tab" aria-selected={value === t.key} className="tab whitespace-nowrap" onClick={() => onChange(t.key)}>
          {t.label}
          {t.count !== undefined && <span className="fig ml-1.5 text-xs text-muted">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function PageHeader({ title, children, actions }: { title: ReactNode; children?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-4 lg:flex-nowrap">
      <div className="min-w-0 flex-1">
        <h1 className="max-w-[60ch] text-[1.6rem]">{title}</h1>
        {children && <div className="mt-1.5 text-sm text-muted">{children}</div>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function OrgLink({ id, name }: { id?: string | null; name?: string | null }) {
  if (!id) return <span>{name ?? "—"}</span>;
  return <Link className="link" to={`/companies/${encodeURIComponent(id)}`}>{name ?? id}</Link>;
}

export function TenderLink({ ocid, title }: { ocid: string; title?: string | null }) {
  return <Link className="link" to={`/tenders/${ocid}`}>{title ?? ocid}</Link>;
}

export function Methodology({ children }: { children: ReactNode }) {
  return (
    <details className="mt-3 text-xs text-muted">
      <summary className="cursor-pointer select-none font-medium">How this is calculated</summary>
      <p className="mt-1 max-w-[80ch] leading-relaxed">{children}</p>
    </details>
  );
}
