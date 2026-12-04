import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import Markdown from "react-markdown";
import { Link, useParams, useSearchParams } from "react-router";
import { AnalystWorkspace } from "../analyst/AnalystWorkspace";
import { api, type S } from "../api/client";
import { RangeRow } from "../components/charts";
import { GraphView, NodeDetails } from "../components/GraphView";
import { Badge, Empty, ErrorNote, Methodology, OrgLink, PageHeader, Panel, Query, Skeleton, Stat, Tabs, TenderLink } from "../components/ui";
import { date, humanize, money, num, OUTCOME_LABEL, outcomeTone, STATUS_LABEL } from "../lib/format";

type Tab = "overview" | "competitors" | "pricing" | "requirements" | "documents" | "graph";
type Row = Record<string, any>;

function useTender<T>(ocid: string, part: string, enabled = true) {
  return useQuery({ queryKey: ["tender", ocid, part], queryFn: () => api.get<T>(`/tenders/${ocid}${part}`), enabled });
}

export function TenderPage() {
  const { ocid = "" } = useParams();
  const [sp, setSp] = useSearchParams();
  const tab = (sp.get("tab") as Tab) ?? "overview";
  const aiOpen = sp.get("ai") === "1";
  const setParam = (k: string, v: string | null) => { const n = new URLSearchParams(sp); if (v) n.set(k, v); else n.delete(k); setSp(n, { replace: true }); };
  const tender = useTender<S["TenderDetail"]>(ocid, "");
  const similar = useTender<S["SimilarResponse"]>(ocid, "/similar");
  const comps = useTender<S["CompetitorsResponse"]>(ocid, "/competitors");
  const reqs = useTender<S["RequirementRow"][]>(ocid, "/requirements");
  const docs = useTender<S["DocumentRow"][]>(ocid, "/documents");

  if (tender.isPending) return <Skeleton rows={8} />;
  if (tender.error) return <ErrorNote error={tender.error} retry={() => tender.refetch()} />;
  const t = tender.data!;
  return (
    <>
      <PageHeader title={t.title ?? t.ocid}
        actions={<>
          <button className="btn" onClick={() => setParam("tab", "requirements")}>Assess fit</button>
          <button className="btn btn-primary" aria-expanded={aiOpen} onClick={() => setParam("ai", aiOpen ? null : "1")}>
            {aiOpen ? "Close analyst" : "Ask AI"}
          </button>
        </>}>
        <span className="flex flex-wrap items-center gap-y-1 [&>*+*]:ml-3 [&>*+*]:border-l [&>*+*]:border-rule-2 [&>*+*]:pl-3">
          <OrgLink id={t.buyer_id} name={t.buyer_name} />
          <span>{t.procurement_method ?? "—"}</span>
          <span><Badge tone={t.status === "active" ? "good" : undefined}>{t.status_details ?? STATUS_LABEL[t.status ?? ""] ?? t.status}</Badge></span>
          <span className="fig text-xs">{t.ocid}</span>
          {t.source_url && <a className="link" href={t.source_url} target="_blank" rel="noreferrer">Official record</a>}
        </span>
      </PageHeader>

      <div className={`grid gap-4 ${aiOpen ? "xl:grid-cols-[minmax(0,1fr)_30rem]" : ""}`}>
        <div className="min-w-0 space-y-4 @container">
          <Panel bodyClass="grid grid-cols-2 gap-5 p-4 @3xl:grid-cols-4">
            <Stat label="Estimated value" value={money(t.amount, t.currency, { compact: true })} note={t.currency ?? undefined} />
            <Stat label="Submission deadline" value={date(t.submission_deadline)} note={`Published ${date(t.date_published)}`} />
            <Stat label="Similar tenders" value={similar.data ? num(similar.data.items.length) : "…"} note="by category, text and buyer" />
            <Stat label="Likely competitors" value={comps.data ? num(comps.data.items.length) : "…"} note="from similar processes" />
          </Panel>

          <Panel bodyClass="p-0">
            <div className="px-3 pt-1">
              <Tabs label="Tender sections" value={tab} onChange={(k) => setParam("tab", k === "overview" ? null : k)} tabs={[
                { key: "overview", label: "Overview" }, { key: "competitors", label: "Competitors", count: comps.data?.items.length },
                { key: "pricing", label: "Pricing" }, { key: "requirements", label: "Requirements", count: reqs.data?.length },
                { key: "documents", label: "Documents", count: docs.data?.length }, { key: "graph", label: "Knowledge graph" },
              ]} />
            </div>
            <div className="p-4" role="tabpanel">
              {tab === "overview" && <OverviewTab t={t} ocid={ocid} similar={similar} />}
              {tab === "competitors" && <CompetitorsTab ocid={ocid} comps={comps} />}
              {tab === "pricing" && <PricingTab ocid={ocid} />}
              {tab === "requirements" && <RequirementsTab ocid={ocid} reqs={reqs} />}
              {tab === "documents" && <DocumentsTab docs={docs} />}
              {tab === "graph" && <GraphTab ocid={ocid} />}
            </div>
          </Panel>
        </div>
        {aiOpen && (
          <aside className="panel h-[calc(100dvh-7rem)] min-h-[560px] overflow-hidden xl:sticky xl:top-4" aria-label="AI analyst">
            <AnalystWorkspace tenderOcid={ocid} compact />
          </aside>
        )}
      </div>
    </>
  );
}

function OverviewTab({ t, ocid, similar }: { t: S["TenderDetail"]; ocid: string; similar: ReturnType<typeof useTender<S["SimilarResponse"]>> }) {
  const bidders = useTender<S["BiddersResponse"]>(ocid, "/bidders");
  return (
    <div className="space-y-6">
      {t.description && t.description !== t.title && <p className="max-w-[80ch] text-sm leading-relaxed">{t.description}</p>}
      <div className="flex flex-wrap gap-1.5">
        {t.categories.map((c) => <Badge key={c.id} title={`UNSPSC ${c.code}`}>{c.name ?? c.code}</Badge>)}
      </div>
      <section>
        <h3 className="mb-2">Bidders and outcomes</h3>
        <Query q={bidders} isEmpty={(d) => d.bids.length === 0}
          empty={<Empty title="No bidders published yet">{t.status === "active" ? "The tender is still open." : "DNCP published no tenderers for this process."}</Empty>}>
          {(d) => (
            <>
              <div className="overflow-x-auto">
                <table className="table" data-testid="bidders-table">
                  <thead><tr><th>Organization</th><th>Outcome</th><th>Basis</th><th className="num">Offer</th></tr></thead>
                  <tbody>
                    {d.bids.map((b) => (
                      <tr key={b.id}>
                        <td>{b.orgs.map((o, i) => <span key={o.id ?? i}>{i > 0 && " + "}<OrgLink id={o.id} name={o.name} /></span>)}
                          {b.consortium && <Badge>Consortium</Badge>}</td>
                        <td><Badge tone={outcomeTone(b.outcome)} title={b.outcome_reason}>{OUTCOME_LABEL[b.outcome] ?? b.outcome}</Badge></td>
                        <td className="text-xs text-muted">{b.bid_kind === "bid_record" ? "Bid record" : "Listed tenderer"}</td>
                        <td className="num">{money(b.amount, b.currency)}{b.amount_basis === "sum_of_item_offers" && <div className="text-[0.68rem] text-muted">sum of item offers</div>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Methodology>{d.methodology}</Methodology>
            </>
          )}
        </Query>
      </section>
      <section>
        <h3 className="mb-2">Similar historical tenders</h3>
        <Query q={similar} isEmpty={(d) => d.items.length === 0} empty={<Empty title="No comparable tenders found" />}>
          {(d) => (
            <>
              <ul className="divide-y divide-rule text-sm">
                {d.items.slice(0, 8).map((s) => (
                  <li key={s.ocid} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 py-2">
                    <div className="min-w-0 flex-1"><TenderLink ocid={s.ocid} title={s.title} />
                      <div className="text-xs text-muted">{s.buyer_name} · {date(s.date_published)} · {s.reasons.join("; ")}</div></div>
                    <span className="fig text-xs">{money(s.amount, s.currency, { compact: true })}</span>
                  </li>
                ))}
              </ul>
              <Methodology>{d.methodology}</Methodology>
            </>
          )}
        </Query>
      </section>
      {t.items.length > 0 && (
        <section>
          <h3 className="mb-2">Items requested <span className="fig text-xs font-normal text-muted">{t.item_count}</span></h3>
          <div className="max-h-80 overflow-auto">
            <table className="table">
              <thead><tr><th>Description</th><th>UNSPSC</th><th className="num">Quantity</th><th className="num">Est. unit price</th></tr></thead>
              <tbody>{t.items.slice(0, 60).map((i) => (
                <tr key={i.id}><td>{i.description}</td><td className="fig text-xs">{i.unspsc}</td>
                  <td className="num">{num(i.quantity)} {i.unit}</td><td className="num">{money(i.unit_amount, i.currency)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}

function CompetitorsTab({ comps }: { ocid: string; comps: ReturnType<typeof useTender<S["CompetitorsResponse"]>> }) {
  return (
    <Query q={comps} isEmpty={(d) => d.items.length === 0}
      empty={<Empty title="No likely competitors">No organization took part in tenders similar to this one.</Empty>}>
      {(d) => (
        <>
          <p className="mb-3 text-sm text-muted">Ranked by how often each organization took part in the {d.similar_considered} most similar
            historical tenders and with this buyer. This is a ranking of past behaviour, not a chance of winning.</p>
          <div className="overflow-x-auto">
            <table className="table" data-testid="competitors-table">
              <thead><tr><th>Organization</th><th className="num">Similar tenders</th><th className="num">Won</th><th className="num">Same buyer</th><th>Evidence</th></tr></thead>
              <tbody>{d.items.map((c) => (
                <tr key={c.id}>
                  <td><OrgLink id={c.id} name={c.name} />{c.ruc && <div className="fig text-[0.7rem] text-muted">RUC {c.ruc}</div>}</td>
                  <td className="num">{num(c.signals.participation)}</td><td className="num">{num(c.signals.wins_in_similar)}</td>
                  <td className="num">{num(c.signals.same_buyer_processes)}</td>
                  <td className="max-w-[26rem] text-xs">{c.evidence_tenders.slice(0, 2).map((e) => (
                    <div key={e.ocid} className="truncate"><TenderLink ocid={e.ocid} title={e.title} /> <span className="text-muted">· {OUTCOME_LABEL[e.outcome] ?? e.outcome}</span></div>
                  ))}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          <Methodology>{d.methodology}</Methodology>
        </>
      )}
    </Query>
  );
}

function PricingTab({ ocid }: { ocid: string }) {
  const q = useTender<S["PricingResponse"]>(ocid, "/pricing");
  return (
    <Query q={q} isEmpty={(d) => d.items.length === 0 && d.tender_bids.length === 0}
      empty={<Empty title="No price data">This tender's items have no UNSPSC code to compare with, and no bid amounts were published.</Empty>}>
      {(d) => (
        <div className="space-y-5">
          {d.tender_bids.length > 0 && (
            <section>
              <h3 className="mb-2">Offers on this tender</h3>
              <table className="table"><tbody>{d.tender_bids.map((b: Row) => (
                <tr key={b.bid_id}><td>{b.organization}</td><td><Badge tone={outcomeTone(b.outcome)}>{OUTCOME_LABEL[b.outcome] ?? b.outcome}</Badge></td>
                  <td className="num">{money(b.amount, b.currency)}</td></tr>
              ))}</tbody></table>
            </section>
          )}
          <section className="space-y-4">
            <h3>Historical unit prices for comparable items</h3>
            {d.items.map((it) => {
              const all = [it.estimated_unit_price, it.offered_unit_price, it.winning_offer_unit_price, it.unsuccessful_offer_unit_price];
              const max = Math.max(1, ...all.map((s) => s.max ?? 0));
              const fmt = (v: number) => money(v, it.item.currency, { compact: true });
              return (
                <div key={it.item.id} className="rounded-[var(--radius-input)] border border-rule p-3" data-testid="price-item">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <p className="text-sm font-medium">{it.item.description}</p>
                    <span className="text-xs text-muted">this tender estimates {money(it.item.estimated_unit_price, it.item.currency)} per {it.item.unit}</span>
                  </div>
                  <p className="mb-2 text-xs text-muted">{it.comparable_basis}{it.excluded_incomparable ? ` · ${it.excluded_incomparable} incomparable excluded` : ""}</p>
                  <div className="space-y-1.5">
                    <RangeRow label="Buyer estimates" stats={it.estimated_unit_price} max={max} format={fmt} />
                    <RangeRow label="All offers" stats={it.offered_unit_price} max={max} format={fmt} />
                    <RangeRow label="Winning offers" stats={it.winning_offer_unit_price} max={max} format={fmt} />
                    <RangeRow label="Unsuccessful offers" stats={it.unsuccessful_offer_unit_price} max={max} format={fmt} />
                  </div>
                </div>
              );
            })}
          </section>
          <Methodology>{d.methodology}</Methodology>
        </div>
      )}
    </Query>
  );
}

const REC_LABEL: Record<string, string> = {
  recommended: "Recommended", conditional: "Conditional", not_recommended: "Not recommended", insufficient_information: "Insufficient information",
};

function Assessment({ ocid }: { ocid: string }) {
  const m = useMutation({ mutationFn: () => api.post<S["Assessment"]>(`/tenders/${ocid}/assessments`) });
  const a = m.data;
  return (
    <section className="rounded-[var(--radius-card)] border border-rule bg-paper p-4" data-testid="assessment">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3>Bid / no-bid assessment</h3>
          <p className="text-xs text-muted">Matches these requirements against <Link className="link" to="/company-profile">your company profile</Link>. Rules decide every status.</p>
        </div>
        <button className="btn btn-primary" disabled={m.isPending} onClick={() => m.mutate()}>
          {m.isPending ? "Assessing…" : a ? "Assess again" : "Assess my fit"}
        </button>
      </div>
      {m.error && <div className="mt-3"><ErrorNote error={m.error} /></div>}
      {a && (
        <div className="mt-4 space-y-3 text-sm">
          <div className="flex items-center gap-2">
            <span className="label">Recommendation</span>
            <Badge tone={outcomeTone(a.recommendation)}>{REC_LABEL[a.recommendation]}</Badge>
          </div>
          <div className="prose-answer max-w-[80ch]"><Markdown>{a.ai_summary ?? a.summary}</Markdown></div>
          <div className="grid gap-3 md:grid-cols-3">
            {([["Not met", a.unmet_requirements, "bad"], ["To verify", a.requirements_to_verify, "warn"], ["Met", a.matched_requirements, "good"]] as const).map(([label, rows, tone]) => (
              <div key={label} className="min-w-0">
                <p className="mb-1.5 flex items-center gap-2"><Badge tone={tone}>{label}</Badge><span className="fig text-xs text-muted">{rows.length}</span></p>
                {rows.length === 0 ? <p className="text-xs text-muted">None</p> : (
                  <ul className="space-y-2">{rows.slice(0, 8).map((r: Row) => (
                    <li key={r.id} className="text-xs leading-snug">
                      <span className="text-muted">{humanize(r.obligation)} · {humanize(r.category)}</span>
                      <p>{r.description}</p>
                      <p className="text-muted">{r.reason}</p>
                    </li>
                  ))}</ul>
                )}
                {rows.length > 8 && <p className="mt-1 text-xs text-muted">and {rows.length - 8} more in the list below</p>}
              </div>
            ))}
          </div>
          {a.commercial_risks.length > 0 && <p><span className="label">Commercial risks:</span> {a.commercial_risks.join("; ")}</p>}
          {a.next_steps.length > 0 && (
            <div><p className="label">Next steps</p><ol className="ml-5 list-decimal">{a.next_steps.map((s) => <li key={s}>{s}</li>)}</ol></div>
          )}
          <Methodology>{a.methodology}</Methodology>
        </div>
      )}
    </section>
  );
}

function RequirementsTab({ ocid, reqs }: { ocid: string; reqs: ReturnType<typeof useTender<S["RequirementRow"][]>> }) {
  const [cat, setCat] = useState<string>("");
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div className="space-y-4">
      <Assessment ocid={ocid} />
      <Query q={reqs} isEmpty={(d) => d.length === 0}
        empty={<Empty title="No requirements extracted yet">This tender's pliego has not been processed. Run the document flow for it to extract requirements.</Empty>}>
        {(d) => {
          const cats = [...new Set(d.map((r) => r.category))];
          const rows = cat ? d.filter((r) => r.category === cat) : d;
          return (
            <>
              <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by category">
                <button className="btn btn-sm" aria-pressed={!cat} onClick={() => setCat("")}>All {d.length}</button>
                {cats.map((c) => (
                  <button key={c} className="btn btn-sm" aria-pressed={cat === c} onClick={() => setCat(c)}>
                    {humanize(c)} <span className="fig text-muted">{d.filter((r) => r.category === c).length}</span>
                  </button>
                ))}
              </div>
              <ul className="divide-y divide-rule" data-testid="requirements-list">
                {rows.map((r) => (
                  <li key={r.id} className="py-2 text-sm">
                    <button className="w-full text-left" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>
                      <span className="flex flex-wrap items-center gap-1.5">
                        <Badge tone={r.obligation === "mandatory" ? undefined : "warn"}>{humanize(r.obligation)}</Badge>
                        <span className="text-xs text-muted">{humanize(r.category)}</span>
                        {r.needs.filter(Boolean).map((n: Row) => <Badge key={n.id}>{n.name}</Badge>)}
                      </span>
                      <span className="mt-1 block">{r.description}</span>
                    </button>
                    {open === r.id && (
                      <div className="mt-2 space-y-1 rounded-[var(--radius-input)] bg-paper p-3 text-xs">
                        <p className="label">Original text in the document</p>
                        <blockquote className="border-l-2 border-rule-2 pl-2 italic text-ink-2">{r.source_text}</blockquote>
                        <p className="text-muted">{r.document_title} · {r.section_title}{r.page ? ` · page ${r.page}` : ""} · confidence {r.confidence ?? "—"} · {r.extraction_method}</p>
                        {r.document_url && <a className="link" href={r.document_url} target="_blank" rel="noreferrer">Open source document</a>}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            </>
          );
        }}
      </Query>
    </div>
  );
}

function DocumentsTab({ docs }: { docs: ReturnType<typeof useTender<S["DocumentRow"][]>> }) {
  return (
    <Query q={docs} isEmpty={(d) => d.length === 0} empty={<Empty title="No documents published" />}>
      {(d) => (
        <table className="table">
          <thead><tr><th>Document</th><th>Type</th><th>Processing</th><th className="num">Sections</th></tr></thead>
          <tbody>{d.map((x) => (
            <tr key={x.id}>
              <td className="max-w-[30rem]">{x.url ? <a className="link" href={x.url} target="_blank" rel="noreferrer">{x.title ?? x.id}</a> : x.title}
                <div className="text-xs text-muted">{x.format ?? "unknown format"} · {date(x.date_published)}</div></td>
              <td className="text-xs">{x.is_pliego ? <Badge>Pliego</Badge> : x.document_type_details ?? humanize(x.document_type)}</td>
              <td className="text-xs">{x.processed ? <Badge tone="good">Processed</Badge> : x.processing_error ? <Badge tone="bad" title={x.processing_error}>Failed</Badge> : <span className="text-muted">Not processed</span>}</td>
              <td className="num">{x.sections || "—"}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </Query>
  );
}

function GraphTab({ ocid }: { ocid: string }) {
  const q = useTender<S["GraphResponse"]>(ocid, "/graph");
  const [node, setNode] = useState<S["GraphNode"] | null>(null);
  return (
    <Query q={q} skeleton={6}>
      {(g) => (
        <div className="grid min-h-[520px] overflow-hidden rounded-[var(--radius-input)] border border-rule lg:grid-cols-[minmax(0,1fr)_18rem]">
          <GraphView graph={g} selected={node?.id} onSelect={setNode} height={520} />
          <div className="border-t border-rule p-3 lg:border-t-0 lg:border-l">
            {node ? <NodeDetails node={node} /> : <p className="text-sm text-muted">Select a node to see its properties. <Link className="link" to={`/graph?focus=tender:${ocid}`}>Explore further</Link></p>}
          </div>
        </div>
      )}
    </Query>
  );
}
