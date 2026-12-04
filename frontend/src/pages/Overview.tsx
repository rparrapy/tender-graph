import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api, type S } from "../api/client";
import { BarList, MonthlyBars } from "../components/charts";
import { OrgLink, PageHeader, Panel, Query, Stat, TenderLink } from "../components/ui";
import { date, money, num } from "../lib/format";

type Row = Record<string, any>;

export function OverviewPage() {
  const q = useQuery({ queryKey: ["stats"], queryFn: () => api.get<S["Overview"]>("/stats") });
  return (
    <>
      <PageHeader title="Overview" actions={<Link className="btn btn-primary" to="/tenders?status=active">Browse open tenders</Link>}>
        IT procurement in Paraguay: who buys, who bids and who wins. Every figure is counted from the imported records.
      </PageHeader>
      <Query q={q} skeleton={8}>
        {(d) => (
          <div className="space-y-4">
            <Panel bodyClass="grid grid-cols-2 gap-5 p-4 sm:grid-cols-3 xl:grid-cols-6">
              <Stat label="Procurement processes" value={num(d.tenders)} />
              <Stat label="Organizations" value={num(d.organizations)} note={`${num(d.participating_organizations)} took part as bidders`} />
              <Stat label="Bids and tenderers" value={num(d.bids)} />
              <Stat label="Awards" value={num(d.awards)} />
              <Stat label="Documents" value={num(d.documents)} />
              <Stat label="Coverage" value={(d.coverage?.years as string) ?? "—"} note={(d.coverage?.category_filter as string) ?? undefined} />
            </Panel>
            <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
              <Panel title="Tenders published per month">
                <MonthlyBars height={300} label="Tenders per month" valueLabel="Tenders published" data={d.activity.map((a: Row) => ({ month: a.month, value: a.tenders }))} />
              </Panel>
              <Panel title="Largest open tenders" bodyClass="p-0">
                <table className="table">
                  <tbody>
                    {d.opportunities.slice(0, 4).map((o: Row) => (
                      <tr key={o.ocid}>
                        <td><span className="line-clamp-2"><TenderLink ocid={o.ocid} title={o.title} /></span><div className="text-xs text-muted">{o.buyer_name} · closes {date(o.submission_deadline)}</div></td>
                        <td className="num">{money(o.amount, o.currency, { compact: true })}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Panel>
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Panel title="Top buyers">
                <BarList label="Top buyers by tenders published" format={(v) => `${v} tenders`}
                  items={d.top_buyers.map((b: Row) => ({ key: b.id, label: <OrgLink id={b.id} name={b.name} />, value: b.tenders }))} />
              </Panel>
              <Panel title="Top categories">
                <BarList label="Top UNSPSC categories" format={(v) => `${v} tenders`}
                  items={d.top_categories.map((c: Row) => ({
                    key: c.code, value: c.tenders,
                    label: <Link className="link" to={`/tenders?category=${c.code}`}>{c.name ?? c.code}</Link>,
                  }))} />
              </Panel>
            </div>
          </div>
        )}
      </Query>
    </>
  );
}
