import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { api, type S } from "../api/client";
import { BarList, MonthlyBars } from "../components/charts";
import { GraphView, NodeDetails } from "../components/GraphView";
import { Badge, Empty, ErrorNote, Methodology, OrgLink, PageHeader, Panel, Query, Skeleton, Stat, TenderLink } from "../components/ui";
import { date, money, num, OUTCOME_LABEL, outcomeTone, pct } from "../lib/format";

type Row = Record<string, any>;

export function CompaniesPage() {
  const [sp, setSp] = useSearchParams();
  const [q, setQ] = useState(sp.get("q") ?? "");
  const role = sp.get("role") ?? "";
  const page = Number(sp.get("page") ?? 1);
  const query = useQuery({
    queryKey: ["orgs", sp.toString()],
    queryFn: () => api.get<S["OrganizationPage"]>("/organizations", { q: sp.get("q"), role, page, page_size: 25 }),
    placeholderData: keepPreviousData,
  });
  const set = (k: string, v: string) => { const n = new URLSearchParams(sp); if (v) n.set(k, v); else n.delete(k); if (k !== "page") n.delete("page"); setSp(n); };
  return (
    <>
      <PageHeader title="Companies">Suppliers and government buyers, identified by RUC. Organizations without one stay separate.</PageHeader>
      <Panel bodyClass="p-0">
        <form className="flex flex-wrap items-end gap-3 border-b border-rule p-3" onSubmit={(e) => { e.preventDefault(); set("q", q.trim()); }}>
          <div className="min-w-[16rem] flex-1">
            <label className="label" htmlFor="oq">Search by name or RUC</label>
            <input id="oq" className="input mt-1" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. Tigo, 80012345" />
          </div>
          <div>
            <label className="label" htmlFor="or">Role</label>
            <select id="or" className="input mt-1" value={role} onChange={(e) => set("role", e.target.value)}>
              <option value="">Any role</option><option value="tenderer">Bidder</option><option value="supplier">Awarded supplier</option><option value="buyer">Buyer</option>
            </select>
          </div>
          <button className="btn btn-primary" type="submit">Search</button>
        </form>
        <div className="p-3">
          <Query q={query} skeleton={10} isEmpty={(d) => d.items.length === 0} empty={<Empty title="No organizations match" />}>
            {(d) => (
              <>
                <table className="table" data-testid="org-table">
                  <thead><tr><th>Organization</th><th>Roles</th><th className="num">Processes bid</th><th className="num">Tenders published</th></tr></thead>
                  <tbody>{d.items.map((o) => (
                    <tr key={o.id}>
                      <td><OrgLink id={o.id} name={o.name} /><div className="fig text-[0.7rem] text-muted">{o.ruc ? `RUC ${o.ruc}` : o.id_scheme ?? "unresolved"}</div></td>
                      <td className="text-xs">{(o.roles ?? "").split(";").filter(Boolean).join(", ")}</td>
                      <td className="num">{num(o.participations)}</td><td className="num">{num(o.published)}</td>
                    </tr>
                  ))}</tbody>
                </table>
                <nav aria-label="Pagination" className="mt-3 flex items-center justify-between text-sm">
                  <span className="text-muted">{num(d.total)} organizations</span>
                  <div className="flex gap-2">
                    <button className="btn btn-sm" disabled={page <= 1} onClick={() => set("page", String(page - 1))}>Previous</button>
                    <button className="btn btn-sm" disabled={page * d.page_size >= d.total} onClick={() => set("page", String(page + 1))}>Next</button>
                  </div>
                </nav>
              </>
            )}
          </Query>
        </div>
      </Panel>
    </>
  );
}

export function CompanyPage() {
  const id = decodeURIComponent(useParams().id ?? "");
  const org = useQuery({ queryKey: ["org", id], queryFn: () => api.get<S["OrganizationDetail"]>(`/organizations/${encodeURIComponent(id)}`) });
  const intel = useQuery({ queryKey: ["org", id, "intel"], queryFn: () => api.get<S["OrganizationIntelligence"]>(`/organizations/${encodeURIComponent(id)}/intelligence`) });
  const [showGraph, setShowGraph] = useState(false);
  if (org.isPending) return <Skeleton rows={8} />;
  if (org.error) return <ErrorNote error={org.error} retry={() => org.refetch()} />;
  const o = org.data!;
  return (
    <>
      <PageHeader title={o.name ?? o.id}
        actions={<Link className="btn btn-primary" to={`/analyst?org=${encodeURIComponent(o.id)}`}>Ask AI about this company</Link>}>
        <span className="flex flex-wrap items-center gap-y-1 [&>*+*]:ml-3 [&>*+*]:border-l [&>*+*]:border-rule-2 [&>*+*]:pl-3">
          <span className="fig">{o.ruc ? `RUC ${o.ruc}` : o.identifier ?? "No RUC"}</span>
          {o.entity_type && <span>{o.entity_type}</span>}
          {o.region && <span>{o.region}</span>}
          {!o.resolved && <Badge tone="warn" title="No RUC or SICP code; never merged by name">Unresolved identity</Badge>}
        </span>
      </PageHeader>
      <Query q={intel} skeleton={8}>
        {(i) => (
          <div className="space-y-4">
            <Panel bodyClass="grid grid-cols-2 gap-5 p-4 md:grid-cols-5">
              <Stat label="Processes bid" value={num(i.participations)} />
              <Stat label="Won" value={num(i.awarded_processes + i.partially_awarded_processes)} note={i.partially_awarded_processes ? `${i.partially_awarded_processes} partially` : undefined} />
              <Stat label="Lost" value={num(i.unsuccessful_processes + i.disqualified_processes)} />
              <Stat label="Win rate" value={pct(i.win_rate)} note={`over ${i.win_rate_basis} decided processes`} />
              <Stat label="Awarded value" value={i.awarded_value_by_currency[0] ? money(i.awarded_value_by_currency[0].total, i.awarded_value_by_currency[0].currency, { compact: true }) : "—"}
                note={i.awarded_value_by_currency.length > 1 ? "other currencies listed below" : undefined} />
            </Panel>
            <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
              <Panel title="Participation per month">
                {i.activity.length ? <MonthlyBars label="Processes bid per month, won highlighted" valueLabel="Processes bid" secondaryLabel="Won"
                  data={i.activity.map((a: Row) => ({ month: a.month, value: a.participations, secondary: a.wins }))} />
                  : <Empty title="No bidding activity">This organization has not bid in the imported processes.</Empty>}
                <p className="mt-2 flex items-center gap-3 text-xs text-muted">
                  <span className="flex items-center gap-1"><span className="inline-block size-2.5 bg-rule-2" /> processes bid</span>
                  <span className="flex items-center gap-1"><span className="inline-block size-2.5 bg-accent-2" /> won</span>
                </p>
              </Panel>
              <Panel title="Frequent competitors">
                {i.frequent_competitors.length ? (
                  <BarList label="Competitors by shared processes" format={(v) => `${v} shared`}
                    items={i.frequent_competitors.map((c) => ({ key: c.id, value: c.shared_processes, label: <OrgLink id={c.id} name={c.name} /> }))} />
                ) : <Empty title="No shared processes" />}
              </Panel>
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Panel title="Main customers">
                {i.main_customers.length ? <BarList label="Buyers by processes" format={(v) => `${v} processes`}
                  items={i.main_customers.map((b: Row) => ({ key: b.id, value: b.processes, label: <><OrgLink id={b.id} name={b.name} /> <span className="text-xs text-muted">· won {b.wins}</span></> }))} />
                  : <Empty title="No customers yet" />}
              </Panel>
              <Panel title="Main categories">
                {i.main_categories.length ? <BarList label="Categories by processes" format={(v) => `${v} processes`}
                  items={i.main_categories.map((c: Row) => ({ key: c.code, value: c.processes, label: c.name ?? c.code }))} />
                  : <Empty title="No categories" />}
              </Panel>
            </div>
            <Panel title="Procurement history" bodyClass="p-0">
              {i.history.length ? (
                <div className="max-h-[28rem] overflow-auto">
                  <table className="table" data-testid="history-table">
                    <thead><tr><th>Tender</th><th>Buyer</th><th>Published</th><th>Outcome</th><th className="num">Offer</th></tr></thead>
                    <tbody>{i.history.map((h: Row) => (
                      <tr key={h.ocid}><td className="max-w-[28rem]"><TenderLink ocid={h.ocid} title={h.title} /></td><td>{h.buyer_name}</td>
                        <td className="fig text-xs">{date(h.date_published)}</td>
                        <td><Badge tone={outcomeTone(h.outcome)}>{OUTCOME_LABEL[h.outcome] ?? h.outcome}</Badge></td>
                        <td className="num">{money(h.bid_amount, h.bid_currency)}</td></tr>
                    ))}</tbody>
                  </table>
                </div>
              ) : <div className="p-4"><Empty title="No bids recorded" /></div>}
              <div className="px-4 pb-3"><Methodology>{i.methodology}</Methodology></div>
            </Panel>
            <Panel title="Relationship graph" actions={<button className="btn btn-sm" onClick={() => setShowGraph((v) => !v)}>{showGraph ? "Hide" : "Show graph"}</button>} bodyClass="p-0">
              {showGraph ? <OrgGraph id={id} /> : <p className="p-4 text-sm text-muted">Buyers, tenders, bids and awards connected to this organization.</p>}
            </Panel>
          </div>
        )}
      </Query>
    </>
  );
}

function OrgGraph({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["org", id, "graph"], queryFn: () => api.get<S["GraphResponse"]>(`/organizations/${encodeURIComponent(id)}/graph`) });
  const [node, setNode] = useState<S["GraphNode"] | null>(null);
  return (
    <Query q={q}>
      {(g) => (
        <div className="grid min-h-[480px] lg:grid-cols-[minmax(0,1fr)_18rem]">
          <GraphView graph={g} selected={node?.id} onSelect={setNode} height={480} />
          <div className="border-t border-rule p-3 lg:border-t-0 lg:border-l">{node ? <NodeDetails node={node} /> : <p className="text-sm text-muted">Select a node.</p>}</div>
        </div>
      )}
    </Query>
  );
}
