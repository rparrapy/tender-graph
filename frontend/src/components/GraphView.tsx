import { lazy, Suspense, useMemo, useState, type ReactNode } from "react";
import type { GraphEdge as RGEdge, GraphNode as RGNode, Theme } from "reagraph";
import type { S } from "../api/client";
import { Badge, Empty } from "./ui";

const GraphCanvas = lazy(() => import("reagraph").then((m) => ({ default: m.GraphCanvas })));

export type Graph = S["GraphResponse"];
type GNode = S["GraphNode"];

/** One hue per entity family, at matched lightness so no type shouts; the accent is kept for selection. */
export const TYPE_COLOR: Record<string, string> = {
  Tender: "#5b7fa6", Organization: "#5e8a64", Bid: "#c08a3e", Award: "#3f8f8a", Contract: "#6c8f9e", Category: "#9a918a",
  Lot: "#a89c90", Item: "#b5aca3", BidItem: "#c4bab0", Document: "#8a6fa6", DocumentSection: "#a28bbb", Requirement: "#b27a4a",
  CompanyProfile: "#c0607a", Capability: "#6a6fb0", Certification: "#4f93a8", Brand: "#5a8fc0", KnowledgeAssertion: "#b07090",
};
const color = (t: string) => TYPE_COLOR[t] ?? "#9a918a";

const THEME: Theme = {
  canvas: { background: "#fdfbf8", fog: null },
  node: { fill: "#9a918a", activeFill: "#c2553f", opacity: 1, selectedOpacity: 1, inactiveOpacity: 0.4,
    label: { color: "#2a2421", stroke: "#fdfbf8", activeColor: "#c2553f" } },
  ring: { fill: "#c2553f", activeFill: "#c2553f" },
  edge: { fill: "#cfc6bd", activeFill: "#c2553f", opacity: 0.9, selectedOpacity: 1, inactiveOpacity: 0.3,
    label: { color: "#6f655d", stroke: "#fdfbf8", activeColor: "#c2553f", fontSize: 5 } },
  arrow: { fill: "#cfc6bd", activeFill: "#c2553f" },
  lasso: { background: "rgba(194,85,63,0.08)", border: "#c2553f" },
};

function webglAvailable(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

export function Legend({ types }: { types: string[] }) {
  return (
    <ul aria-label="Legend" className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-ink-2">
      {types.map((t) => (
        <li key={t} className="flex items-center gap-1.5">
          <span className="inline-block size-2.5 rounded-full" style={{ background: color(t) }} />
          {t}
        </li>
      ))}
    </ul>
  );
}

/** Accessible text view of the same graph: used when WebGL is missing and offered as a toggle otherwise. */
function GraphList({ graph, highlighted, onSelect, selected }: {
  graph: Graph; highlighted: Set<string>; onSelect: (n: GNode) => void; selected?: string | null;
}) {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const sorted = [...graph.nodes].sort((a, b) => Number(highlighted.has(b.id)) - Number(highlighted.has(a.id)));
  return (
    <div className="h-full overflow-auto p-3 text-sm" data-testid="graph-list">
      <ul className="space-y-1">
        {sorted.map((n) => {
          const rels = graph.edges.filter((e) => e.source === n.id).slice(0, 6);
          return (
            <li key={n.id}>
              <button onClick={() => onSelect(n)} aria-pressed={selected === n.id}
                className={`w-full rounded px-2 py-1 text-left hover:bg-paper-2 ${selected === n.id ? "bg-paper-2" : ""} ${highlighted.has(n.id) ? "font-medium" : ""}`}>
                <span className="mr-2 inline-block size-2 rounded-full" style={{ background: color(n.type) }} />
                <span className="text-muted">{n.type}</span> · {n.label}
              </button>
              {rels.length > 0 && (
                <ul className="ml-6 text-xs text-muted">
                  {rels.map((e) => <li key={e.id}>{e.label} → {byId.get(e.target)?.label ?? e.target}</li>)}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function GraphView({ graph, highlighted = [], selected, onSelect, height = 460, showEdgeLabels = false,
  hiddenTypes, toolbar, onExpand }: {
  graph: Graph; highlighted?: string[]; selected?: string | null; onSelect?: (n: GNode | null) => void; height?: number | string;
  showEdgeLabels?: boolean; hiddenTypes?: Set<string>; toolbar?: ReactNode; onExpand?: (n: GNode) => void;
}) {
  const [gl] = useState(webglAvailable);
  const [asList, setAsList] = useState(false);
  const visible = useMemo(() => {
    const nodes = graph.nodes.filter((n) => !hiddenTypes?.has(n.type));
    const ids = new Set(nodes.map((n) => n.id));
    return { ...graph, nodes, edges: graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target)) };
  }, [graph, hiddenTypes]);
  const hl = useMemo(() => new Set(highlighted), [highlighted]);
  const nodes: RGNode[] = visible.nodes.map((n) => ({
    id: n.id, label: n.label.length > 42 ? `${n.label.slice(0, 40)}…` : n.label, fill: color(n.type),
    size: 4 + 6 * (n.relevance ?? 0.5), data: n,
  }));
  const edges: RGEdge[] = visible.edges.map((e) => ({
    id: e.id, source: e.source, target: e.target, label: e.label, dashed: e.derived,
  }));
  const actives = hl.size ? [...hl, ...visible.edges.filter((e) => hl.has(e.source) && hl.has(e.target)).map((e) => e.id)] : [];
  const types = [...new Set(visible.nodes.map((n) => n.type))];

  if (!graph.nodes.length) return <Empty title="No connected records">This record has no relationships to show yet.</Empty>;
  const list = !gl || asList;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule px-3 py-2">
        <Legend types={types} />
        <div className="flex items-center gap-2">
          {toolbar}
          {graph.truncated && <Badge tone="warn" title="Limited to the most relevant records">Truncated</Badge>}
          {gl && (
            <button className="btn btn-sm" onClick={() => setAsList((v) => !v)} aria-pressed={asList}>
              {asList ? "Show graph" : "Show as list"}
            </button>
          )}
        </div>
      </div>
      <div className="relative min-h-0 flex-1" style={{ height }} data-testid="graph-canvas">
        {!gl && <p className="px-3 pt-2 text-xs text-muted">Graph rendering needs WebGL; showing the records as a list.</p>}
        {list ? (
          <GraphList graph={visible} highlighted={hl} selected={selected} onSelect={(n) => onSelect?.(n)} />
        ) : (
          <Suspense fallback={<div className="skeleton absolute inset-3" />}>
            <GraphCanvas nodes={nodes} edges={edges} theme={THEME} layoutType="forceDirected2d" draggable
              labelType={showEdgeLabels ? "all" : "nodes"} edgeArrowPosition="end" edgeLabelPosition="natural"
              selections={selected ? [selected] : []} actives={actives}
              onNodeClick={(n) => onSelect?.(n.data as GNode)} onNodeDoubleClick={(n) => onExpand?.(n.data as GNode)}
              onCanvasClick={() => onSelect?.(null)} />
          </Suspense>
        )}
      </div>
    </div>
  );
}

export function NodeDetails({ node, onExpand, extra }: { node: GNode; onExpand?: (n: GNode) => void; extra?: ReactNode }) {
  const props = Object.entries(node.properties ?? {}).filter(([k, v]) => v !== null && v !== "" && !k.startsWith("source_record"));
  const route = node.type === "Tender" && node.properties?.ocid ? `/tenders/${node.properties.ocid}`
    : node.type === "Organization" ? `/companies/${encodeURIComponent(node.id)}` : null;
  return (
    <div className="space-y-3 text-sm" data-testid="node-details">
      <div>
        <div className="flex items-center gap-2 text-xs text-muted">
          <span className="inline-block size-2.5 rounded-full" style={{ background: color(node.type) }} />{node.type}
        </div>
        <p className="mt-1 font-medium leading-snug">{node.label}</p>
        <p className="fig mt-0.5 break-all text-[0.7rem] text-muted">{node.id}</p>
      </div>
      <div className="flex flex-wrap gap-2">
        {route && <a className="btn btn-sm" href={route}>Open page</a>}
        {onExpand && <button className="btn btn-sm" onClick={() => onExpand(node)}>Expand neighbors</button>}
        {node.sourceUrl && <a className="btn btn-sm" href={node.sourceUrl} target="_blank" rel="noreferrer">Source</a>}
      </div>
      {extra}
      <dl className="grid grid-cols-[minmax(0,8rem)_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs">
        {props.slice(0, 24).map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="truncate text-muted">{k.replace(/_/g, " ")}</dt>
            <dd className="break-words">{String(v)}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
