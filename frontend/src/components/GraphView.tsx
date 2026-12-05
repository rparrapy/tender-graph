import { forwardRef, lazy, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { GraphCanvasProps, GraphCanvasRef, GraphEdge as RGEdge, GraphNode as RGNode, Theme } from "reagraph";
import type { S } from "../api/client";
import { num } from "../lib/format";
import { Badge, Empty } from "./ui";

/** Fullscreen for a graph workspace: `ref` goes on the element that covers the window while `full` is set. The browser's
 * own fullscreen is used too when it allows it; Escape, or leaving the browser's fullscreen, ends it. */
export function useFullscreen() {
  const ref = useRef<HTMLDivElement>(null);
  const [full, setFull] = useState(false);
  const setFullscreen = (on: boolean) => {
    setFull(on);
    if (on) ref.current?.requestFullscreen?.().catch(() => {});
    else if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  };
  useEffect(() => {
    if (!full) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setFull(false); };
    const onChange = () => { if (!document.fullscreenElement) setFull(false); };
    window.addEventListener("keydown", onKey);
    document.addEventListener("fullscreenchange", onChange);
    return () => { window.removeEventListener("keydown", onKey); document.removeEventListener("fullscreenchange", onChange); };
  }, [full]);
  return { ref, full, setFullscreen };
}

export function FullscreenControls({ fs }: { fs: ReturnType<typeof useFullscreen> }) {
  return (
    <button className="btn btn-sm" onClick={() => fs.setFullscreen(!fs.full)} aria-pressed={fs.full}
      title={fs.full ? "Leave fullscreen (Esc)" : "Fill the screen with the graph"}>{fs.full ? "Exit fullscreen" : "Fullscreen"}</button>
  );
}

/** White building glyph on a transparent PNG, drawn with the 2D canvas API: PNG textures load in every WebGL browser,
 * while SVG data URLs fail in some, which left buyer nodes invisible. */
let glyph: string | null = null;
function buyerGlyph(): string {
  if (glyph) return glyph;
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d")!;
  g.scale(2, 2);
  g.fillStyle = "#fff";
  g.beginPath(); g.moveTo(32, 12); g.lineTo(51, 22); g.lineTo(13, 22); g.closePath(); g.fill();
  g.fillRect(14, 24, 36, 3);
  for (const x of [18, 26, 34, 42]) g.fillRect(x, 29, 4, 14);
  g.fillRect(13, 45, 38, 4);
  glyph = c.toDataURL("image/png");
  return glyph;
}

/** Buyers render as a sphere in their colour (always visible, even if the texture fails) with the glyph on top. */
const GraphCanvas = lazy(() => import("reagraph").then((m) => ({
  default: forwardRef<GraphCanvasRef, GraphCanvasProps>((props, ref) => (
    <m.GraphCanvas ref={ref} {...props} renderNode={(p) => (p.node.data && kind(p.node.data as GNode) === "Buyer" ? (
      <>
        <m.Sphere {...p} />
        <m.Icon {...p} image={buyerGlyph()} size={p.size * 2.4} />
      </>
    ) : <m.Sphere {...p} />)} />
  )),
})));

export type Graph = S["GraphResponse"];
type GNode = S["GraphNode"];

/** One hue per entity family, at matched lightness so no type shouts; the accent is kept for selection. */
export const TYPE_COLOR: Record<string, string> = {
  Tender: "#5b7fa6", Vendor: "#5e8a64", Bid: "#c08a3e", Award: "#3f8f8a", Contract: "#6c8f9e", Category: "#9a918a",
  Lot: "#a89c90", Item: "#b5aca3", BidItem: "#c4bab0", Document: "#8a6fa6", DocumentSection: "#a28bbb", Requirement: "#b27a4a",
  CompanyProfile: "#c0607a", Capability: "#6a6fb0", Certification: "#4f93a8", Brand: "#5a8fc0", KnowledgeAssertion: "#b07090",
  Buyer: "#56606e",
};
const color = (t: string) => TYPE_COLOR[t] ?? "#9a918a";

/** Buyers and vendors are both Organization records; the graph names the role. A government buyer gets its own
 * colour and a building icon; every other organization is a vendor (tenderer or supplier). */
export const kind = (n: GNode) => (n.type === "Organization" ? (n.properties?.is_buyer ? "Buyer" : "Vendor") : n.type);
export const BUYER_ICON = `data:image/svg+xml,${encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 64 64"><circle cx="32" cy="32" r="31" fill="${TYPE_COLOR.Buyer}"/>` +
  `<g fill="#fff"><path d="M32 12 51 22H13z"/><rect x="14" y="24" width="36" height="3"/><rect x="18" y="29" width="4" height="14"/>` +
  `<rect x="26" y="29" width="4" height="14"/><rect x="34" y="29" width="4" height="14"/><rect x="42" y="29" width="4" height="14"/>` +
  `<rect x="13" y="45" width="38" height="4"/></g></svg>`)}`;

/** Records with an amount are sized by log10 of their value in guaraníes (USD already converted by the API at the
 * record's date): 1 million ₲ is smallest, 100 billion ₲ largest. Other nodes size by relevance. */
export function nodeSize(n: GNode): number {
  if (kind(n) === "Buyer") return 9;
  const v = n.properties?.amount_pyg;
  if (typeof v === "number" && v > 0) return 3 + Math.min(1, Math.max(0, (Math.log10(v) - 6) / 5)) * 11;
  return 4 + 6 * (n.relevance ?? 0.5);
}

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
          {t === "Buyer" ? <img src={BUYER_ICON} alt="" className="size-3" />
            : <span className="inline-block size-2.5 rounded-full" style={{ background: color(t) }} />}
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
                <span className="mr-2 inline-block size-2 rounded-full" style={{ background: color(kind(n)) }} />
                <span className="text-muted">{kind(n)}</span> · {n.label}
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
  hiddenTypes, toolbar, onExpand, centerOn }: {
  graph: Graph; highlighted?: string[]; selected?: string | null; onSelect?: (n: GNode | null) => void; height?: number | string;
  showEdgeLabels?: boolean; hiddenTypes?: Set<string>; toolbar?: ReactNode; onExpand?: (n: GNode) => void;
  /** The starting node: "Recenter" brings it back to the middle at the default zoom. */
  centerOn?: string | null;
}) {
  const canvas = useRef<GraphCanvasRef | null>(null);
  const [gl] = useState(webglAvailable);
  const [asList, setAsList] = useState(false);
  const visible = useMemo(() => {
    const nodes = graph.nodes.filter((n) => !hiddenTypes?.has(kind(n)));
    const ids = new Set(nodes.map((n) => n.id));
    return { ...graph, nodes, edges: graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target)) };
  }, [graph, hiddenTypes]);
  const hl = useMemo(() => new Set(highlighted), [highlighted]);
  const nodes: RGNode[] = visible.nodes.map((n) => ({
    id: n.id, label: n.label.length > 42 ? `${n.label.slice(0, 40)}…` : n.label, fill: color(kind(n)),
    size: nodeSize(n), data: n,
  }));
  const edges: RGEdge[] = visible.edges.map((e) => ({
    id: e.id, source: e.source, target: e.target, label: e.label, dashed: e.derived,
  }));
  const actives = hl.size ? [...hl, ...visible.edges.filter((e) => hl.has(e.source) && hl.has(e.target)).map((e) => e.id)] : [];
  const types = [...new Set(visible.nodes.map(kind))];
  const recenter = () => {
    const c = canvas.current;
    if (!c) return;
    c.resetControls(true);
    const start = centerOn && visible.nodes.some((n) => n.id === centerOn) ? centerOn : null;
    // The starting node and its direct neighbours, so the view is centred on it at a readable zoom.
    const around = start ? [start, ...visible.edges.flatMap((e) => (e.source === start ? [e.target] : e.target === start ? [e.source] : []))] : undefined;
    c.fitNodesInView(around, { animated: true });
  };

  if (!graph.nodes.length) return <Empty title="No connected records">This record has no relationships to show yet.</Empty>;
  const list = !gl || asList;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule px-3 py-2">
        <Legend types={types} />
        <div className="flex items-center gap-2">
          {toolbar}
          {graph.truncated && <Badge tone="warn" title="Limited to the most relevant records">Truncated</Badge>}
          {!list && <button className="btn btn-sm" onClick={recenter} title="Reset the zoom and center the starting node">Recenter</button>}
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
            <GraphCanvas ref={canvas} nodes={nodes} edges={edges} theme={THEME} layoutType="forceDirected2d" draggable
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

/** Shown first, in this order; the rest follow as stored. */
const FIRST = ["tender_title", "buyer_name", "outcome", "status", "amount", "currency", "amount_pyg", "fx_rate", "fx_rate_date", "date",
  "date_published"];

function value(v: unknown): string {
  if (typeof v === "number") return num(v);
  if (typeof v === "boolean") return v ? "yes" : "no";
  return String(v);
}

export function NodeDetails({ node, onExpand, onCollapse, extra }: {
  node: GNode; onExpand?: (n: GNode) => void; onCollapse?: (n: GNode) => void; extra?: ReactNode;
}) {
  const p = node.properties ?? {};
  const props = Object.entries(p)
    .filter(([k, v]) => v !== null && v !== "" && !k.startsWith("source_record") && k !== "buyer_id" && k !== "fx_source"
      && !(k === "amount_pyg" && p.currency === "PYG"))
    .sort(([a], [b]) => (FIRST.indexOf(a) + 1 || 99) - (FIRST.indexOf(b) + 1 || 99));
  const route = node.type === "Tender" && p.ocid ? `/tenders/${p.ocid}`
    : node.type === "Organization" ? `/companies/${encodeURIComponent(node.id)}` : null;
  const k = kind(node);
  return (
    <div className="space-y-3 text-sm" data-testid="node-details">
      <div>
        <div className="flex items-center gap-2 text-xs text-muted">
          {k === "Buyer" ? <img src={BUYER_ICON} alt="" className="size-3" />
            : <span className="inline-block size-2.5 rounded-full" style={{ background: color(k) }} />}
          {k === "Buyer" ? "Government buyer" : k}
        </div>
        <p className="mt-1 font-medium leading-snug">{node.label}</p>
        <p className="fig mt-0.5 break-all text-[0.7rem] text-muted">{node.id}</p>
      </div>
      <div className="flex flex-wrap gap-2">
        {route && <a className="btn btn-sm" href={route}>Open page</a>}
        {onCollapse ? <button className="btn btn-sm" onClick={() => onCollapse(node)}>Collapse neighbors</button>
          : onExpand && <button className="btn btn-sm" onClick={() => onExpand(node)}>Expand neighbors</button>}
        {node.sourceUrl && <a className="btn btn-sm" href={node.sourceUrl} target="_blank" rel="noreferrer">Source</a>}
      </div>
      {extra}
      <dl className="grid grid-cols-[minmax(0,8rem)_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs">
        {props.slice(0, 26).map(([key, v]) => (
          <div key={key} className="contents">
            <dt className="truncate text-muted">{key === "amount_pyg" ? "amount in PYG" : key === "buyer_name" ? "buyer" : key.replace(/_/g, " ")}</dt>
            <dd className="break-words">
              {key === "buyer_name" && p.buyer_id ? <a className="underline" href={`/companies/${encodeURIComponent(p.buyer_id)}`}>{String(v)}</a>
                : <span className={typeof v === "number" ? "fig" : undefined} title={key === "fx_rate" ? p.fx_source : undefined}>{value(v)}</span>}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
