const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
const whole = new Intl.NumberFormat("en");

export function money(amount: number | null | undefined, currency?: string | null, opts: { compact?: boolean } = {}): string {
  if (amount === null || amount === undefined) return "—";
  const n = opts.compact ? compact.format(amount) : whole.format(Math.round(amount));
  return currency ? `${n} ${currency}` : n;
}

export const num = (n: number | null | undefined) => (n === null || n === undefined ? "—" : whole.format(n));

export const pct = (x: number | null | undefined, digits = 0) =>
  x === null || x === undefined ? "—" : `${(x * 100).toFixed(digits)}%`;

export function date(d: string | null | undefined): string {
  if (!d) return "—";
  const t = new Date(d.length === 7 ? `${d}-01` : d);
  if (Number.isNaN(t.getTime())) return d;
  return t.toLocaleDateString("en-GB", { day: d.length === 7 ? undefined : "numeric", month: "short", year: "numeric" });
}

export const OUTCOME_LABEL: Record<string, string> = {
  awarded: "Awarded",
  partially_awarded: "Partially awarded",
  unsuccessful: "Unsuccessful",
  disqualified: "Disqualified",
  withdrawn: "Withdrawn",
  pending: "Pending",
  unknown: "Unknown",
};

export function outcomeTone(o: string | null | undefined): "good" | "bad" | "warn" | undefined {
  if (o === "awarded" || o === "partially_awarded" || o === "met" || o === "recommended") return "good";
  if (o === "unsuccessful" || o === "disqualified" || o === "not_met" || o === "not_recommended") return "bad";
  if (o === "conditional" || o === "unknown") return "warn";
  return undefined;
}

export const STATUS_LABEL: Record<string, string> = {
  active: "Open",
  complete: "Complete",
  cancelled: "Cancelled",
  unsuccessful: "Unsuccessful",
  planning: "Planning",
};

export const humanize = (s: string | null | undefined) => (s ? s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : "—");

export const portalUrl = (ocid: string) =>
  `https://www.contrataciones.gov.py/licitaciones/convocatoria/${ocid.split("-").slice(-2, -1)[0]}.html`;
