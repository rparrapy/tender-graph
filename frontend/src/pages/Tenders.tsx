import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router";
import { api, type S } from "../api/client";
import { Badge, Empty, PageHeader, Panel, Query, TenderLink } from "../components/ui";
import { date, money, num, STATUS_LABEL } from "../lib/format";

const STATUSES = ["active", "complete", "unsuccessful", "cancelled"] as const;

export function TendersPage() {
  const [sp, setSp] = useSearchParams();
  const params = Object.fromEntries(sp.entries());
  const page = Number(params.page ?? 1);
  const [q, setQ] = useState(params.q ?? "");
  const query = useQuery({
    queryKey: ["tenders", params],
    queryFn: () => api.get<S["TenderPage"]>("/tenders", { ...params, page_size: 25, sort: params.sort ?? (params.q ? "relevance" : "date") }),
    placeholderData: keepPreviousData,
  });
  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(sp);
    for (const [k, v] of Object.entries(patch)) if (v) next.set(k, v); else next.delete(k);
    if (!("page" in patch)) next.delete("page");
    setSp(next);
  };
  return (
    <>
      <PageHeader title="Tenders">Search by what is being bought, the buyer or the call number. Official text stays in Spanish.</PageHeader>
      <Panel bodyClass="p-0">
        <form className="flex flex-wrap items-end gap-3 border-b border-rule p-3" onSubmit={(e) => { e.preventDefault(); set({ q: q.trim() || null }); }}>
          <div className="min-w-[16rem] flex-1">
            <label className="label" htmlFor="tq">Search</label>
            <input id="tq" className="input mt-1" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. switches, firewall, servidores" />
          </div>
          <div>
            <label className="label" htmlFor="ts">Status</label>
            <select id="ts" className="input mt-1" value={params.status ?? ""} onChange={(e) => set({ status: e.target.value || null })}>
              <option value="">Any status</option>
              {STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="tc">UNSPSC code</label>
            <input id="tc" className="input mt-1 w-32" inputMode="numeric" defaultValue={params.category ?? ""} placeholder="4322"
              onBlur={(e) => set({ category: /^\d{2,8}$/.test(e.target.value) ? e.target.value : null })} />
          </div>
          <div>
            <label className="label" htmlFor="tsort">Sort</label>
            <select id="tsort" className="input mt-1" value={params.sort ?? ""} onChange={(e) => set({ sort: e.target.value || null })}>
              <option value="">{params.q ? "Relevance" : "Newest"}</option>
              <option value="date">Newest</option><option value="amount">Largest value</option><option value="deadline">Deadline</option>
            </select>
          </div>
          <button className="btn btn-primary" type="submit">Search</button>
          {sp.size > 0 && <button type="button" className="btn" onClick={() => { setQ(""); setSp(new URLSearchParams()); }}>Clear</button>}
        </form>
        <div className="p-3">
          <Query q={query} skeleton={10} isEmpty={(d) => d.items.length === 0}
            empty={<Empty title="No tenders match">Try fewer words or clear the filters.</Empty>}>
            {(d) => (
              <>
                <p className="mb-2 text-xs text-muted" aria-live="polite">{num(d.total)} tenders</p>
                <div className="overflow-x-auto">
                  <table className="table" data-testid="tender-table">
                    <thead><tr><th>Tender</th><th>Buyer</th><th>Status</th><th>Published</th><th className="num">Estimated value</th></tr></thead>
                    <tbody>
                      {d.items.map((t) => (
                        <tr key={t.ocid}>
                          <td className="max-w-[34rem]"><TenderLink ocid={t.ocid} title={t.title} /><div className="fig text-[0.7rem] text-muted">{t.ocid}</div></td>
                          <td className="max-w-[16rem]">{t.buyer_name}</td>
                          <td><Badge tone={t.status === "active" ? "good" : undefined}>{STATUS_LABEL[t.status ?? ""] ?? t.status}</Badge></td>
                          <td className="fig whitespace-nowrap text-xs">{date(t.date_published)}</td>
                          <td className="num">{money(t.amount, t.currency)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <nav aria-label="Pagination" className="mt-3 flex items-center justify-between text-sm">
                  <span className="text-muted">Page {page} of {Math.max(1, Math.ceil(d.total / d.page_size))}</span>
                  <div className="flex gap-2">
                    <button className="btn btn-sm" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}>Previous</button>
                    <button className="btn btn-sm" disabled={page * d.page_size >= d.total} onClick={() => set({ page: String(page + 1) })}>Next</button>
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
