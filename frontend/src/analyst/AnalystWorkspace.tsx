import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type S } from "../api/client";
import { FullscreenControls, GraphView, NodeDetails, useFullscreen } from "../components/GraphView";
import { Empty, SidePanel, Tabs } from "../components/ui";
import { Chat, EvidenceList } from "./Chat";
import { useAnalyst, type Turn } from "./useAnalyst";

/** Fullscreen grid columns for each combination of open side panels (static strings, so Tailwind sees them). */
const COLS: Record<string, string> = {
  "11": "lg:grid-cols-[20rem_minmax(0,1fr)_19rem]", "10": "lg:grid-cols-[20rem_minmax(0,1fr)_2.25rem]",
  "01": "lg:grid-cols-[2.25rem_minmax(0,1fr)_19rem]", "00": "lg:grid-cols-[2.25rem_minmax(0,1fr)_2.25rem]",
};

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
  const fs = useFullscreen();
  const [showSources, setShowSources] = useState(true);
  const [showDetails, setShowDetails] = useState(true);
  const latest = [...analyst.turns].reverse().find((t) => t.response) ?? null;
  const turn = picked && analyst.turns.includes(picked) ? picked : latest;
  const r = turn?.response;
  const highlighted = active && r ? r.graph.evidence_nodes?.[active] ?? r.evidence.find((e) => e.id === active)?.node_ids ?? [] : [];
  const disabled = features.data && !features.data.ai_analyst
    ? "The AI analyst is turned off because no language model is configured. Set XAI_API_KEY and restart the API." : null;

  const sources = r && (
    <EvidenceList evidence={r.evidence} active={active} onPick={(id) => setActive(active === id ? null : id)} />
  );
  // Fullscreen lays out sources, graph and node details side by side; either side panel can be hidden.
  const graph = r && (
    <GraphView graph={r.graph} highlighted={highlighted} selected={node?.id} onSelect={setNode} height="100%"
      toolbar={<FullscreenControls fs={fs} />} />
  );
  const evidencePanel = (
    <div ref={fs.ref} className={fs.full ? "fixed inset-0 z-[var(--z-modal)] bg-paper p-2" : "h-full min-h-0"}>
      <div className={`flex h-full min-h-0 flex-col ${fs.full ? "panel" : ""}`} data-testid="evidence-panel">
        <div className={`flex items-center justify-between gap-2 px-3 ${fs.full ? "border-b border-rule py-2" : "pt-2"}`}>
          <h2 className="text-[0.95rem]">Supporting evidence</h2>
          {!fs.full && <Tabs label="Evidence view" value={view} onChange={setView}
            tabs={[{ key: "graph", label: "Graph" }, { key: "sources", label: "Sources", count: r?.evidence.length }]} />}
        </div>
        <div className="min-h-0 flex-1">
          {!r ? (
            <div className="p-3"><Empty title="No evidence yet">Ask a question; the records behind the answer appear here.</Empty></div>
          ) : fs.full ? (
            <div className={`grid h-full min-h-0 lg:grid-rows-[minmax(0,1fr)] ${COLS[`${+showSources}${+showDetails}`]}`}>
              <SidePanel side="left" name="sources" open={showSources} onToggle={() => setShowSources((v) => !v)}
                className="p-3 pr-10" testId="evidence-sources">{sources}</SidePanel>
              <div className="relative min-h-[320px]">{graph}</div>
              <SidePanel side="right" name="details" open={showDetails} onToggle={() => setShowDetails((v) => !v)}
                className="p-3" testId="evidence-details">
                {node ? <NodeDetails node={node} /> : <p className="pr-8 text-sm text-muted">Select a node to see its properties and source.</p>}
              </SidePanel>
            </div>
          ) : view === "graph" ? (
            <div className="grid h-full min-h-0 grid-rows-[minmax(0,1fr)_auto]">
              {graph}
              {node && <div className="max-h-56 overflow-auto border-t border-rule p-3"><NodeDetails node={node} /></div>}
            </div>
          ) : (
            <div className="h-full overflow-auto p-3">{sources}</div>
          )}
        </div>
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
