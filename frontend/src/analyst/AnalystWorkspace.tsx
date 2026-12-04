import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type S } from "../api/client";
import { GraphView, NodeDetails } from "../components/GraphView";
import { Empty, Tabs } from "../components/ui";
import { Chat, EvidenceList } from "./Chat";
import { useAnalyst, type Turn } from "./useAnalyst";

const SUGGESTIONS = {
  tender: ["Who are the most likely competitors for this tender?", "How much were comparable historical offers?",
    "Should my company bid on this tender?"],
  org: ["Which buyers does this supplier win with most?", "Who does this supplier compete against?",
    "In which recent processes did this supplier lose?"],
  none: ["Who are the main suppliers of networking equipment?", "Which suppliers participate often but rarely win?",
    "Which government institutions buy cybersecurity services?"],
};

/** Conversation beside its supporting evidence: clicking a citation highlights the records it names in the graph. */
export function AnalystWorkspace({ tenderOcid, organizationId, compact = false }: {
  tenderOcid?: string | null; organizationId?: string | null; compact?: boolean;
}) {
  const analyst = useAnalyst({ tenderOcid, organizationId });
  const features = useQuery({ queryKey: ["features"], queryFn: () => api.get<S["Features"]>("/config/features") });
  const [picked, setPicked] = useState<Turn | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [node, setNode] = useState<S["GraphNode"] | null>(null);
  const [view, setView] = useState<"graph" | "sources">("graph");
  const latest = [...analyst.turns].reverse().find((t) => t.response) ?? null;
  const turn = picked && analyst.turns.includes(picked) ? picked : latest;
  const r = turn?.response;
  const highlighted = active && r ? r.graph.evidence_nodes?.[active] ?? r.evidence.find((e) => e.id === active)?.node_ids ?? [] : [];
  const disabled = features.data && !features.data.ai_analyst
    ? "The AI analyst is turned off because no language model is configured. Set XAI_API_KEY and restart the API." : null;

  const evidencePanel = (
    <div className="flex h-full min-h-0 flex-col" data-testid="evidence-panel">
      <div className="flex items-center justify-between gap-2 px-3 pt-2">
        <h2 className="text-[0.95rem]">Supporting evidence</h2>
        <Tabs label="Evidence view" value={view} onChange={setView}
          tabs={[{ key: "graph", label: "Graph" }, { key: "sources", label: "Sources", count: r?.evidence.length }]} />
      </div>
      <div className="min-h-0 flex-1">
        {!r ? (
          <div className="p-3"><Empty title="No evidence yet">Ask a question; the records behind the answer appear here.</Empty></div>
        ) : view === "graph" ? (
          <div className="grid h-full min-h-0 grid-rows-[minmax(0,1fr)_auto]">
            <GraphView graph={r.graph} highlighted={highlighted} selected={node?.id} onSelect={setNode} height="100%" />
            {node && <div className="max-h-56 overflow-auto border-t border-rule p-3"><NodeDetails node={node} /></div>}
          </div>
        ) : (
          <div className="h-full overflow-auto p-3">
            <EvidenceList evidence={r.evidence} active={active} onPick={(id) => setActive(active === id ? null : id)} />
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className={`grid h-full min-h-0 ${compact ? "grid-rows-[minmax(0,1fr)_minmax(0,1fr)]" : "lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]"}`}>
      <div className={`min-h-0 ${compact ? "border-b" : "lg:border-r"} border-rule`}>
        <Chat analyst={analyst} active={active} disabled={disabled}
          suggestions={tenderOcid ? SUGGESTIONS.tender : organizationId ? SUGGESTIONS.org : SUGGESTIONS.none}
          onCite={(id, t) => { setPicked(t); setActive(id); setView("graph"); }}
          onPickTurn={(t) => { if (t !== turn) { setPicked(t); setActive(null); setNode(null); } }} />
      </div>
      <div className="min-h-[360px]">{evidencePanel}</div>
    </div>
  );
}
