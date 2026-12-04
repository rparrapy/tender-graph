import { useCallback, useEffect, useRef, useState } from "react";
import { api, type S } from "../api/client";
import type { Graph } from "../components/GraphView";

export type ToolRun = { id: string; tool: string; label: string; ok?: boolean; error?: string | null; evidence_ids?: string[] };
export type Evidence = {
  id: string; kind: string; title: string; tool: string; node_ids: string[]; source_url?: string | null;
  methodology?: string | null; cited?: boolean;
};
export type AgentResponse = {
  answer: string; summary: string; claims: { text: string; evidence_ids: string[] }[]; evidence: Evidence[];
  graph: Graph; limitations: string[]; suggested_followups: string[]; proposed_knowledge_updates: S["KnowledgeAssertion"][];
};
export type Turn = {
  role: "user" | "assistant"; content: string; tools?: ToolRun[]; response?: AgentResponse; error?: string; streaming?: boolean;
};

/** Parse a text/event-stream body into (event, data) pairs as chunks arrive. */
export async function* readSSE(body: ReadableStream<Uint8Array>): AsyncGenerator<[string, unknown]> {
  const reader = body.pipeThrough(new TextDecoderStream() as unknown as ReadableWritablePair<string, Uint8Array>).getReader();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += value;
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i);
      buf = buf.slice(i + 2);
      let event = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
      }
      if (data.length) yield [event, JSON.parse(data.join("\n"))];
    }
  }
}

const KEY = "tendergraph.session";

export function useAnalyst(context: { tenderOcid?: string | null; organizationId?: string | null }) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const ctxKey = `${KEY}:${context.tenderOcid ?? ""}:${context.organizationId ?? ""}`;
  const abort = useRef<AbortController | null>(null);

  // Restore this context's conversation so follow-ups survive navigation and reloads.
  useEffect(() => {
    const saved = sessionStorage.getItem(ctxKey);
    setTurns([]);
    setSessionId(saved);
    if (!saved) return;
    api.get<S["SessionMessage"][]>(`/agent/sessions/${saved}/messages`)
      .then((ms) => setTurns(ms.map((m) => ({ role: m.role, content: m.content, response: m.response as AgentResponse | undefined }))))
      .catch(() => { sessionStorage.removeItem(ctxKey); setSessionId(null); });
  }, [ctxKey]);

  const send = useCallback(async (content: string) => {
    if (busy || !content.trim()) return;
    setBusy(true);
    setStatus("Starting");
    let sid = sessionId;
    try {
      if (!sid) {
        const s = await api.post<S["SessionResponse"]>("/agent/sessions",
          { tender_ocid: context.tenderOcid ?? null, organization_id: context.organizationId ?? null });
        sid = s.id;
        setSessionId(sid);
        sessionStorage.setItem(ctxKey, sid);
      }
      setTurns((t) => [...t, { role: "user", content }, { role: "assistant", content: "", tools: [], streaming: true }]);
      const update = (fn: (a: Turn) => Turn) => setTurns((t) => [...t.slice(0, -1), fn(t[t.length - 1])]);
      abort.current = new AbortController();
      const res = await fetch(`/api/v1/agent/sessions/${sid}/messages`, {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: abort.current.signal,
        body: JSON.stringify({ content, tender_ocid: context.tenderOcid ?? null, organization_id: context.organizationId ?? null }),
      });
      if (!res.ok || !res.body) throw new Error(`The analyst is unavailable (HTTP ${res.status})`);
      for await (const [event, data] of readSSE(res.body)) {
        const d = data as Record<string, unknown>;
        if (event === "status") setStatus(String(d.message));
        else if (event === "text_delta") update((a) => ({ ...a, content: a.content + String(d.text) }));
        else if (event === "tool_started") {
          setStatus(String(d.label));
          update((a) => ({ ...a, tools: [...(a.tools ?? []), d as unknown as ToolRun] }));
        } else if (event === "tool_completed") {
          update((a) => ({ ...a, tools: (a.tools ?? []).map((t) => (t.id === d.id ? { ...t, ...(d as object) } : t)) }));
        } else if (event === "done") {
          const r = d as unknown as AgentResponse;
          update((a) => ({ ...a, content: r.answer, response: r, streaming: false }));
        } else if (event === "error") update((a) => ({ ...a, error: String(d.message), streaming: false }));
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") {
        setTurns((t) => {
          const last = t[t.length - 1];
          if (last?.role === "assistant") return [...t.slice(0, -1), { ...last, error: (e as Error).message, streaming: false }];
          return [...t, { role: "assistant", content: "", error: (e as Error).message }];
        });
      }
    } finally {
      setBusy(false);
      setStatus(null);
      setTurns((t) => t.map((x) => (x.streaming ? { ...x, streaming: false } : x)));
    }
  }, [busy, sessionId, context.tenderOcid, context.organizationId, ctxKey]);

  const reset = useCallback(() => {
    abort.current?.abort();
    sessionStorage.removeItem(ctxKey);
    setSessionId(null);
    setTurns([]);
  }, [ctxKey]);

  return { turns, send, busy, status, reset, sessionId };
}
