import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, type S } from "../api/client";
import { Badge, Empty, ErrorNote, PageHeader, Panel, Query, Tabs, TenderLink } from "../components/ui";
import { date, humanize, money, OUTCOME_LABEL, outcomeTone } from "../lib/format";

type Kind = "capability" | "certification" | "brand";
const KINDS: { key: Kind; label: string }[] = [
  { key: "capability", label: "Capabilities" }, { key: "certification", label: "Certifications" }, { key: "brand", label: "Brand authorizations" },
];
const PREDICATES = ["has_capability", "lacks_capability", "holds_certification", "lacks_certification", "authorized_for_brand",
  "not_authorized_for_brand", "note"] as const;

export function CompanyProfilePage() {
  const qc = useQueryClient();
  const profile = useQuery({ queryKey: ["company-profile"], queryFn: () => api.get<S["CompanyProfile"]>("/company-profile") });
  const refresh = () => qc.invalidateQueries({ queryKey: ["company-profile"] });
  return (
    <>
      <PageHeader title="My company">
        What TenderGraph knows about your company. Assessments read it; the analyst proposes changes, and nothing changes until you approve.
      </PageHeader>
      <Query q={profile} skeleton={10}>
        {(p) => (
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div className="space-y-4">
              <ProfileForm p={p} onSaved={refresh} />
              <Entities p={p} onChange={refresh} />
            </div>
            <div className="space-y-4">
              <Knowledge onChange={refresh} />
              <Panel title="Official experience">
                {p.organization ? (
                  p.official_experience?.length ? (
                    <table className="table"><tbody>{(p.official_experience ?? []).map((h: Record<string, any>) => (
                      <tr key={h.ocid}><td><TenderLink ocid={h.ocid} title={h.title} /><div className="text-xs text-muted">{h.buyer_name} · {date(h.date_published)}</div></td>
                        <td><Badge tone={outcomeTone(h.outcome)}>{OUTCOME_LABEL[h.outcome] ?? h.outcome}</Badge></td><td className="num">{money(h.amount, h.currency, { compact: true })}</td></tr>
                    ))}</tbody></table>
                  ) : <Empty title="No bids on record">{p.organization.name} has not bid in the imported processes.</Empty>
                ) : <Empty title="Not linked to an official organization">Link your RUC in the profile to see your procurement history, kept separate from what you state yourself.</Empty>}
              </Panel>
            </div>
          </div>
        )}
      </Query>
    </>
  );
}

function ProfileForm({ p, onSaved }: { p: S["CompanyProfile"]; onSaved: () => void }) {
  const [orgQ, setOrgQ] = useState("");
  const [orgId, setOrgId] = useState<string | null>(p.organization?.id ?? null);
  const orgs = useQuery({ queryKey: ["orgs-pick", orgQ], enabled: orgQ.length >= 2,
    queryFn: () => api.get<S["OrganizationPage"]>("/organizations", { q: orgQ, role: "tenderer", page_size: 6 }) });
  const save = useMutation({ mutationFn: (body: S["CompanyProfileUpdate"]) => api.put<S["CompanyProfile"]>("/company-profile", body), onSuccess: onSaved });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const n = (k: string) => (f.get(k) ? Number(f.get(k)) : null);
    save.mutate({
      name: String(f.get("name")), industry: String(f.get("industry") || "") || null, description: p.description ?? null,
      geographic_coverage: String(f.get("geo") || "") || null, min_contract_value: n("min"), max_contract_value: n("max"),
      currency: String(f.get("currency") || "PYG"), restrictions: String(f.get("restrictions") || "") || null, organization_id: orgId,
    });
  };
  const field = "grid gap-1";
  return (
    <Panel title="Profile">
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={submit}>
        <label className={`${field} sm:col-span-2`}><span className="label">Company name</span><input className="input" name="name" required defaultValue={p.name ?? ""} /></label>
        <label className={field}><span className="label">Industry</span><input className="input" name="industry" defaultValue={p.industry ?? ""} /></label>
        <label className={field}><span className="label">Where you deliver</span><input className="input" name="geo" defaultValue={p.geographic_coverage ?? ""} /></label>
        <label className={field}><span className="label">Smallest contract ({p.currency ?? "PYG"})</span><input className="input fig" name="min" type="number" min={0} defaultValue={p.min_contract_value ?? ""} /></label>
        <label className={field}><span className="label">Largest contract ({p.currency ?? "PYG"})</span><input className="input fig" name="max" type="number" min={0} defaultValue={p.max_contract_value ?? ""} /></label>
        <input type="hidden" name="currency" value={p.currency ?? "PYG"} />
        <label className={`${field} sm:col-span-2`}><span className="label">Restrictions</span><textarea className="input" name="restrictions" defaultValue={p.restrictions ?? ""} /></label>
        <div className="sm:col-span-2">
          <span className="label">Official organization (RUC)</span>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-sm">
            {orgId ? <><Badge>{p.organization?.id === orgId ? p.organization.name : orgId}</Badge>
              <button type="button" className="btn btn-sm" onClick={() => setOrgId(null)}>Unlink</button></> : (
              <div className="relative w-full">
                <input className="input" aria-label="Search your organization" placeholder="Search by name or RUC" value={orgQ} onChange={(e) => setOrgQ(e.target.value)} />
                {orgs.data && orgQ.length >= 2 && (
                  <ul className="panel absolute z-[var(--z-dropdown)] mt-1 w-full p-1">
                    {orgs.data.items.map((o) => (
                      <li key={o.id}><button type="button" className="w-full rounded px-2 py-1 text-left hover:bg-paper-2" onClick={() => { setOrgId(o.id); setOrgQ(""); }}>
                        {o.name} <span className="fig text-xs text-muted">{o.ruc}</span></button></li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        </div>
        <div className="flex items-center gap-3 sm:col-span-2">
          <button className="btn btn-primary" type="submit" disabled={save.isPending}>{save.isPending ? "Saving…" : "Save profile"}</button>
          {save.isSuccess && <span className="text-sm text-success" role="status">Saved</span>}
          {save.error && <span className="text-sm text-error" role="alert">{(save.error as Error).message}</span>}
        </div>
      </form>
    </Panel>
  );
}

function Entities({ p, onChange }: { p: S["CompanyProfile"]; onChange: () => void }) {
  const [kind, setKind] = useState<Kind>("capability");
  const [name, setName] = useState("");
  const add = useMutation({ mutationFn: (v: S["EntityCreate"]) => api.post("/company-profile/entities", v), onSuccess: () => { setName(""); onChange(); } });
  const upd = useMutation({ mutationFn: ({ id, status }: { id: string; status: "verified" | "unverified" }) =>
    api.patch(`/company-profile/entities/${encodeURIComponent(id)}`, { verification_status: status }), onSuccess: onChange });
  const del = useMutation({ mutationFn: (id: string) => api.del(`/company-profile/entities/${encodeURIComponent(id)}`), onSuccess: onChange });
  const rows = (p.entities ?? []).filter((e) => e.kind === kind);
  return (
    <Panel title="Capabilities, certifications and brands" bodyClass="p-0">
      <div className="px-3 pt-1">
        <Tabs label="Entity kind" value={kind} onChange={setKind}
          tabs={KINDS.map((k) => ({ ...k, count: (p.entities ?? []).filter((e) => e.kind === k.key).length }))} />
      </div>
      <div className="p-3">
        {rows.length ? (
          <ul className="divide-y divide-rule text-sm" data-testid="entity-list">
            {rows.map((e) => (
              <li key={e.id} className="flex flex-wrap items-center gap-2 py-2">
                <span className="min-w-0 flex-1">{e.name}{e.source_type === "agent_inferred" && <span className="ml-1 text-xs text-muted">from an approved proposal</span>}</span>
                <Badge tone={e.verification_status === "verified" ? "good" : "warn"}>{humanize(e.verification_status)}</Badge>
                <button className="btn btn-sm" onClick={() => upd.mutate({ id: e.id, status: e.verification_status === "verified" ? "unverified" : "verified" })}>
                  Mark {e.verification_status === "verified" ? "unverified" : "verified"}
                </button>
                <button className="btn btn-sm" onClick={() => { if (confirm(`Remove ${e.name}?`)) del.mutate(e.id); }}>Remove</button>
              </li>
            ))}
          </ul>
        ) : <Empty title={`No ${KINDS.find((k) => k.key === kind)!.label.toLowerCase()} yet`}>Add one below so assessments can match it.</Empty>}
        <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (name.trim()) add.mutate({ kind, name: name.trim(), verification_status: "unverified" }); }}>
          <label className="visually-hidden" htmlFor="ent">New {kind}</label>
          <input id="ent" className="input" value={name} onChange={(e) => setName(e.target.value)} minLength={2} maxLength={120}
            placeholder={kind === "certification" ? "e.g. ISO 27001" : kind === "brand" ? "e.g. Cisco" : "e.g. Data center installation"} />
          <button className="btn" type="submit" disabled={add.isPending || name.trim().length < 2}>Add</button>
        </form>
        {(add.error || upd.error || del.error) && <div className="mt-2"><ErrorNote error={add.error ?? upd.error ?? del.error} /></div>}
      </div>
    </Panel>
  );
}

function Knowledge({ onChange }: { onChange: () => void }) {
  const qc = useQueryClient();
  const [status, setStatus] = useState<"proposed" | "approved" | "all">("proposed");
  const q = useQuery({ queryKey: ["knowledge", status], queryFn: () =>
    api.get<S["KnowledgeAssertion"][]>("/company-profile/knowledge", { status: status === "all" ? null : status }) });
  const done = () => { qc.invalidateQueries({ queryKey: ["knowledge"] }); onChange(); };
  const act = useMutation({ mutationFn: ({ id, verb }: { id: string; verb: "approve" | "reject" | "revoke" }) =>
    verb === "revoke" ? api.del(`/company-profile/knowledge/${id}`) : api.post(`/knowledge-proposals/${id}/${verb}`), onSuccess: done });
  const [pred, setPred] = useState<(typeof PREDICATES)[number]>("holds_certification");
  const [value, setValue] = useState("");
  const create = useMutation({ mutationFn: () => api.post("/company-profile/knowledge", { predicate: pred, object_value: value.trim() }),
    onSuccess: () => { setValue(""); done(); } });
  return (
    <Panel title="Knowledge" bodyClass="p-0">
      <div className="px-3 pt-1">
        <Tabs label="Knowledge status" value={status} onChange={setStatus}
          tabs={[{ key: "proposed", label: "Pending review" }, { key: "approved", label: "Approved" }, { key: "all", label: "All" }]} />
      </div>
      <div className="p-3">
        <Query q={q} isEmpty={(d) => d.length === 0} empty={<Empty title={status === "proposed" ? "Nothing to review" : "No knowledge yet"}>
          {status === "proposed" ? "When you tell the analyst something about your company, its proposal waits here." : "Add a fact below."}</Empty>}>
          {(d) => (
            <ul className="divide-y divide-rule text-sm" data-testid="knowledge-list">
              {d.map((a) => (
                <li key={a.id} className="py-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="min-w-0 flex-1"><span className="text-muted">{humanize(a.predicate)}:</span> <strong className="font-medium">{a.object_value}</strong></span>
                    <Badge tone={a.status === "approved" ? "good" : a.status === "proposed" ? "warn" : undefined}>{a.status}</Badge>
                  </div>
                  <p className="mt-0.5 text-xs text-muted">{a.source_type === "agent_inferred" ? "Proposed by the analyst" : "Added by you"} · {date(a.created_at)}
                    {a.evidence ? ` · “${a.evidence}”` : ""}</p>
                  <div className="mt-1.5 flex gap-2">
                    {a.status === "proposed" && <>
                      <button className="btn btn-primary btn-sm" onClick={() => act.mutate({ id: a.id, verb: "approve" })}>Approve</button>
                      <button className="btn btn-sm" onClick={() => act.mutate({ id: a.id, verb: "reject" })}>Reject</button>
                    </>}
                    {a.status === "approved" && <button className="btn btn-sm" onClick={() => act.mutate({ id: a.id, verb: "revoke" })}>Revoke</button>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Query>
        {act.error && <div className="mt-2"><ErrorNote error={act.error} /></div>}
        <form className="mt-3 grid gap-2 border-t border-rule pt-3 sm:grid-cols-[12rem_minmax(0,1fr)_auto]" onSubmit={(e) => { e.preventDefault(); if (value.trim()) create.mutate(); }}>
          <label className="visually-hidden" htmlFor="kp">Fact type</label>
          <select id="kp" className="input" value={pred} onChange={(e) => setPred(e.target.value as typeof pred)}>
            {PREDICATES.map((p) => <option key={p} value={p}>{humanize(p)}</option>)}
          </select>
          <label className="visually-hidden" htmlFor="kv">Value</label>
          <input id="kv" className="input" value={value} onChange={(e) => setValue(e.target.value)} placeholder="e.g. ISO 27001" maxLength={200} />
          <button className="btn" type="submit" disabled={!value.trim() || create.isPending}>Add fact</button>
        </form>
        {create.error && <div className="mt-2"><ErrorNote error={create.error} /></div>}
      </div>
    </Panel>
  );
}
