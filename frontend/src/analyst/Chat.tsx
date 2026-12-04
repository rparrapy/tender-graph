import { useEffect, useRef, useState, type ReactNode } from "react";
import Markdown from "react-markdown";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, type S } from "../api/client";
import { Badge } from "../components/ui";
import type { Evidence, Turn, useAnalyst } from "./useAnalyst";

const CITE = /\[(E\d+(?:\s*,\s*E\d+)*)\]/g;

/** Replace [E3, E5] markers in text children with clickable evidence chips. */
function withCitations(children: ReactNode, active: string | null, onCite: (id: string) => void): ReactNode {
  const walk = (node: ReactNode, key: string): ReactNode => {
    if (typeof node === "string") {
      const parts: ReactNode[] = [];
      let last = 0;
      for (const m of node.matchAll(CITE)) {
        parts.push(node.slice(last, m.index));
        m[1].split(/\s*,\s*/).forEach((id) => parts.push(
          <button key={`${key}-${m.index}-${id}`} className="cite" aria-pressed={active === id} onClick={() => onCite(id)}
            aria-label={`Show evidence ${id}`}>{id}</button>));
        last = (m.index ?? 0) + m[0].length;
      }
      parts.push(node.slice(last));
      return parts;
    }
    if (Array.isArray(node)) return node.map((n, i) => walk(n, `${key}.${i}`));
    return node;
  };
  return walk(children, "c");
}

function Answer({ text, active, onCite }: { text: string; active: string | null; onCite: (id: string) => void }) {
  const cite = (Tag: "p" | "li" | "td") => ({ children }: { children?: ReactNode }) => <Tag>{withCitations(children, active, onCite)}</Tag>;
  return (
    <div className="prose-answer">
      <Markdown components={{ p: cite("p"), li: cite("li"), td: cite("td"), a: ({ children }) => <span>{children}</span> }}>{text}</Markdown>
    </div>
  );
}

function ProposalCard({ p }: { p: S["KnowledgeAssertion"] }) {
  const qc = useQueryClient();
  const [state, setState] = useState(p.status);
  const act = useMutation({
    mutationFn: (verb: "approve" | "reject") => api.post<S["KnowledgeAssertion"]>(`/knowledge-proposals/${p.id}/${verb}`),
    onSuccess: (a) => { setState(a.status); qc.invalidateQueries({ queryKey: ["company-profile"] }); },
  });
  return (
    <div className="mt-2 rounded-[var(--radius-input)] border border-rule-2 bg-paper p-3 text-sm" data-testid="proposal-card">
      <div className="flex items-center justify-between gap-2">
        <span className="label">Proposed company knowledge</span>
        <Badge tone={state === "approved" ? "good" : state === "rejected" ? "bad" : "warn"}>{state}</Badge>
      </div>
      <p className="mt-1"><span className="text-muted">{p.predicate.replace(/_/g, " ")}:</span> <strong>{p.object_value}</strong></p>
      {p.evidence && <p className="mt-0.5 text-xs text-muted">“{p.evidence}”</p>}
      {state === "proposed" && (
        <div className="mt-2 flex gap-2">
          <button className="btn btn-primary btn-sm" disabled={act.isPending} onClick={() => act.mutate("approve")}>Approve</button>
          <button className="btn btn-sm" disabled={act.isPending} onClick={() => act.mutate("reject")}>Reject</button>
        </div>
      )}
      {act.error && <p className="mt-1 text-xs text-error">{(act.error as Error).message}</p>}
    </div>
  );
}

function AssistantTurn({ t, active, onCite }: { t: Turn; active: string | null; onCite: (id: string) => void }) {
  const r = t.response;
  return (
    <div className="space-y-2">
      {!!t.tools?.length && (
        <ul aria-label="Tools used" className="flex flex-wrap gap-1.5">
          {t.tools.map((tool) => (
            <li key={tool.id}>
              <Badge tone={tool.ok === false ? "bad" : undefined} title={tool.error ?? tool.tool}>
                {tool.ok === undefined ? "…" : tool.ok ? "✓" : "✕"} {tool.label ?? tool.tool}
              </Badge>
            </li>
          ))}
        </ul>
      )}
      {t.content && <Answer text={t.content} active={active} onCite={onCite} />}
      {t.streaming && !t.content && <div className="skeleton h-4 w-1/2" />}
      {t.error && <p role="alert" className="text-sm text-error">{t.error}</p>}
      {r?.limitations?.length ? (
        <div className="text-xs text-muted"><span className="font-medium">Data limitations:</span> {r.limitations.join(" ")}</div>
      ) : null}
      {r?.proposed_knowledge_updates?.map((p) => <ProposalCard key={p.id} p={p} />)}
    </div>
  );
}

export function Chat({ analyst, active, onCite, onPickTurn, placeholder, suggestions, disabled }: {
  analyst: ReturnType<typeof useAnalyst>; active: string | null; onCite: (id: string, turn: Turn) => void;
  onPickTurn?: (turn: Turn) => void; placeholder?: string; suggestions: string[]; disabled?: string | null;
}) {
  const [draft, setDraft] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const { turns, send, busy, status } = analyst;
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [turns]);
  const last = [...turns].reverse().find((t) => t.response);
  const followups = last?.response?.suggested_followups?.length ? last.response.suggested_followups : suggestions;
  const submit = (q: string) => { if (!busy && !disabled) { send(q); setDraft(""); } };
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4" aria-live="polite" data-testid="chat-log">
        {turns.length === 0 && (
          <p className="text-sm text-muted">Ask about tenders, competitors, prices or your fit. Answers cite the records they come from.</p>
        )}
        {turns.map((t, i) => t.role === "user" ? (
          <div key={i} className="ml-auto w-fit max-w-[85%] rounded-[var(--radius-card)] bg-board px-3 py-2 text-sm text-board-type">{t.content}</div>
        ) : (
          <div key={i} onClick={() => t.response && onPickTurn?.(t)}>
            <AssistantTurn t={t} active={active} onCite={(id) => onCite(id, t)} />
          </div>
        ))}
        {busy && status && <p className="text-xs text-muted" data-testid="analyst-status">{status}…</p>}
        <div ref={end} />
      </div>
      <div className="border-t border-rule p-3">
        {disabled ? <p className="text-sm text-muted">{disabled}</p> : (
          <>
            <div className="mb-2 flex flex-wrap gap-1.5">
              {followups.slice(0, 3).map((s) => (
                <button key={s} className="btn btn-sm" disabled={busy} onClick={() => submit(s)}>{s}</button>
              ))}
            </div>
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); submit(draft); }}>
              <label className="visually-hidden" htmlFor="ask">Ask the analyst</label>
              <input id="ask" className="input" value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={4000}
                placeholder={placeholder ?? "Ask a procurement question…"} autoComplete="off" />
              <button className="btn btn-primary" disabled={busy || !draft.trim()} type="submit">Ask</button>
            </form>
          </>
        )}
      </div>
    </div>
  );
}

export function EvidenceList({ evidence, active, onPick }: { evidence: Evidence[]; active: string | null; onPick: (id: string) => void }) {
  return (
    <ul className="space-y-1.5 text-sm" aria-label="Evidence">
      {evidence.map((e) => (
        <li key={e.id}>
          <button onClick={() => onPick(e.id)} aria-pressed={active === e.id}
            className={`w-full rounded-[var(--radius-input)] border px-2.5 py-1.5 text-left hover:bg-paper-2 ${active === e.id ? "border-accent-2" : "border-rule"}`}>
            <span className="fig mr-1.5 text-xs text-muted">{e.id}</span>{e.title}
            <span className="mt-0.5 block text-xs text-muted">{e.kind} · {e.tool.replace(/_/g, " ")}{e.cited ? "" : " · not cited"}</span>
          </button>
          {active === e.id && (e.methodology || e.source_url) && (
            <div className="mt-1 px-2.5 text-xs text-muted">
              {e.methodology && <p className="leading-relaxed">{e.methodology}</p>}
              {e.source_url && <a className="link" href={e.source_url} target="_blank" rel="noreferrer">Open source record</a>}
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}
