import { useQuery } from "@tanstack/react-query";
import { api, type S } from "../api/client";
import { Badge, PageHeader, Panel, Query, Stat } from "../components/ui";
import { date, num, pct } from "../lib/format";

const COUNT_ORDER = ["Tender", "Organization", "Bid", "Award", "Contract", "Item", "Document", "DocumentSection", "Requirement"];
const QUALITY: [string, string, (v: any) => string][] = [
  ["processes_imported", "Processes imported", num],
  ["pct_processes_with_bidders", "Processes with at least one bidder", (v) => `${v}%`],
  ["pct_bids_with_price", "Bids with an offer amount", (v) => `${v}%`],
  ["pct_finalized_with_winner", "Finalized processes with a winner", (v) => `${v}%`],
  ["pct_processes_with_documents", "Processes with documents", (v) => `${v}%`],
  ["bid_records", "Bid records with offers", num],
  ["tenderer_records", "Tenderers listed without an offer record", num],
  ["unresolved_organizations", "Organizations without RUC or SICP code", num],
  ["records_rejected", "Records rejected during normalization", num],
  ["orphaned_relationships", "Relationships dropped for missing endpoints", num],
];

export function DataStatusPage() {
  const q = useQuery({ queryKey: ["data-status"], queryFn: () => api.get<S["DataStatus"]>("/data-status") });
  return (
    <>
      <PageHeader title="Data status">Where the data comes from, how complete it is and what it cannot tell you.</PageHeader>
      <Query q={q} skeleton={10}>
        {(d) => {
          const run = (d.last_run ?? {}) as Record<string, any>;
          return (
            <div className="space-y-4">
              <Panel title="Records in the graph" bodyClass="grid grid-cols-2 gap-5 p-4 sm:grid-cols-3 xl:grid-cols-5">
                {COUNT_ORDER.filter((k) => d.counts[k] !== undefined).map((k) => <Stat key={k} label={k} value={num(d.counts[k])} />)}
              </Panel>
              <div className="grid gap-4 lg:grid-cols-2">
                <Panel title="Last historical import">
                  {d.last_run ? (
                    <dl className="grid grid-cols-[minmax(0,12rem)_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-sm">
                      <dt className="text-muted">Source</dt><dd>{run.publisher ?? "—"} {run.dataset_url && <a className="link" href={run.dataset_url} target="_blank" rel="noreferrer">dataset</a>}</dd>
                      <dt className="text-muted">Years</dt><dd>{run.years ?? "—"}{run.coverage_start && <span className="text-muted"> (records dated {date(run.coverage_start)} to {date(run.coverage_end)})</span>}</dd>
                      <dt className="text-muted">Category filter</dt><dd>{run.category_filter ?? "—"}</dd>
                      <dt className="text-muted">Finished</dt><dd>{date(run.finished_at)}</dd>
                      <dt className="text-muted">Embedding model</dt><dd className="break-all">{run.embedding_model ?? "—"} ({run.embedding_dimensions ?? "?"} dims)</dd>
                      {run.license_url && <><dt className="text-muted">License</dt><dd><a className="link" href={run.license_url} target="_blank" rel="noreferrer">Terms of use</a></dd></>}
                    </dl>
                  ) : <p className="text-sm text-muted">No import has been recorded in this database.</p>}
                </Panel>
                <Panel title="Data quality">
                  <ul className="space-y-1.5 text-sm">
                    {QUALITY.filter(([k]) => run[k] !== undefined).map(([k, label, fmt]) => (
                      <li key={k} className="flex justify-between gap-4"><span>{label}</span><span className="fig">{fmt(run[k])}</span></li>
                    ))}
                  </ul>
                </Panel>
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <Panel title="Documents and enrichment">
                  <ul className="space-y-1.5 text-sm">
                    <li className="flex justify-between"><span>Pliegos published</span><span className="fig">{num(d.coverage.pliegos)}</span></li>
                    <li className="flex justify-between"><span>Documents processed</span><span className="fig">{num(d.coverage.documents_processed)}</span></li>
                    <li className="flex justify-between"><span>Documents that failed</span><span className="fig">{num(d.coverage.documents_failed)}</span></li>
                    <li className="flex justify-between"><span>Tenders with extracted requirements</span><span className="fig">{num(d.coverage.tenders_with_requirements)}</span></li>
                    <li className="flex justify-between"><span>Tenders with embeddings</span>
                      <span className="fig">{num(d.coverage.tenders_with_embeddings)} ({pct(d.coverage.tenders_with_embeddings / Math.max(1, d.counts.Tender ?? 1))})</span></li>
                    <li className="flex justify-between"><span>Document sections with embeddings</span><span className="fig">{num(d.coverage.sections_with_embeddings)}</span></li>
                  </ul>
                </Panel>
                <Panel title="Pipelines" actions={<Badge tone={d.prefect_available ? "good" : undefined}>{d.prefect_available ? "Prefect online" : "Prefect not running"}</Badge>}>
                  <p className="text-sm">Ingestion runs as Prefect flows: <code className="fig text-xs">historical_ingestion</code>, <code className="fig text-xs">document_ingestion</code> and <code className="fig text-xs">embedding_enrichment</code>.</p>
                  {d.prefect_ui_url && (d.prefect_available
                    ? <a className="btn mt-3" href={d.prefect_ui_url} target="_blank" rel="noreferrer">Open Prefect UI</a>
                    : <p className="mt-2 text-xs text-muted">Start it with <code className="fig">prefect server start</code> to inspect flow runs.</p>)}
                </Panel>
              </div>
              <Panel title="Known limitations">
                <ul className="ml-5 list-disc space-y-1 text-sm">{(d.known_limitations ?? []).map((l) => <li key={l}>{l}</li>)}</ul>
              </Panel>
            </div>
          );
        }}
      </Query>
    </>
  );
}
