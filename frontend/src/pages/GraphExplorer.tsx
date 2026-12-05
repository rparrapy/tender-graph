import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { api, nodePath, type S } from "../api/client";
import { GraphView, kind, NodeDetails, type Graph } from "../components/GraphView";
import { Empty, ErrorNote, PageHeader, Panel } from "../components/ui";

/** Grid columns for each combination of open side panels (static strings, so Tailwind sees them). */
const COLS: Record<string, string> = {
  "11": "lg:grid-cols-[13rem_minmax(0,1fr)_19rem]", "10": "lg:grid-cols-[13rem_minmax(0,1fr)]",
  "01": "lg:grid-cols-[minmax(0,1fr)_19rem]", "00": "lg:grid-cols-1",
};

const EMPTY: Graph = { nodes: [], edges: [], truncated: false, highlightedNodeIds: [], evidence_nodes: {} };
/** A node remembers which expansion brought it in, so that expansion can be collapsed again. */
type ENode = S["GraphNode"] & { expandedFrom?: string };

function merge(a: Graph, b: Graph, max: number, from?: string): Graph {
  const nodes = new Map(a.nodes.map((n) => [n.id, n]));
  let truncated = a.truncated || b.truncated;
  for (const n of b.nodes) {
    if (nodes.has(n.id)) continue;
    if (nodes.size >= max) { truncated = true; continue; }
    nodes.set(n.id, from ? ({ ...n, expandedFrom: from } as ENode) : n);
  }
  const edges = new Map(a.edges.map((e) => [e.id, e]));
  for (const e of b.edges) if (nodes.has(e.source) && nodes.has(e.target)) edges.set(e.id, e);
  return { ...a, nodes: [...nodes.values()], edges: [...edges.values()], truncated };
}

export function GraphExplorerPage() {
  const [sp, setSp] = useSearchParams();
  const focus = sp.get("focus");
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const [graph, setGraph] = useState<Graph>(EMPTY);
  const [selected, setSelected] = useState<S["GraphNode"] | null>(null);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [labels, setLabels] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [full, setFull] = useState(false);
  const [showFilters, setShowFilters] = useState(true);
  const [showDetails, setShowDetails] = useState(true);
  const shell = useRef<HTMLDivElement>(null);
  const expanded = useMemo(() => new Set((graph.nodes as ENode[]).map((n) => n.expandedFrom).filter(Boolean)), [graph]);
  const features = useQuery({ queryKey: ["features"], queryFn: () => api.get<S["Features"]>("/config/features") });
  const schema = useQuery({ queryKey: ["graph-schema"], queryFn: () => api.get<S["GraphSchemaResponse"]>("/graph/schema") });
  const results = useQuery({
    queryKey: ["graph-search", term], enabled: term.length >= 2,
    queryFn: () => api.get<{ id: string; label: string; type: string }[]>("/graph/search", { q: term }),
  });
  const max = features.data?.max_graph_nodes ?? 150;

  const expand = async (id: string, reset = false) => {
    setLoading(true);
    setError(null);
    try {
      const g = await api.get<Graph>(`/graph/nodes/${nodePath(id)}/neighbors`, { limit: reset ? 49 : 20 });
      setGraph((cur) => (reset ? merge(EMPTY, g, max) : merge(cur, g, max, id)));
      if (reset) setSelected(g.nodes.find((n) => n.id === id) ?? null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  };

  /** Removes what expanding `id` added, and everything expanded from those nodes in turn. */
  const collapse = (id: string) => {
    const gone = new Set<string>();
    let frontier = [id];
    while (frontier.length) {
      const from = new Set(frontier);
      frontier = (graph.nodes as ENode[]).filter((n) => n.expandedFrom && from.has(n.expandedFrom) && !gone.has(n.id)).map((n) => n.id);
      frontier.forEach((x) => gone.add(x));
    }
    setGraph((cur) => ({ ...cur, nodes: cur.nodes.filter((n) => !gone.has(n.id)),
      edges: cur.edges.filter((e) => !gone.has(e.source) && !gone.has(e.target)) }));
    setSelected((s) => (s && gone.has(s.id) ? null : s));
  };
  const toggleNode = (id: string) => (expanded.has(id) ? collapse(id) : expand(id));

  useEffect(() => {
    if (focus) expand(focus, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus]);

  // Fullscreen covers the window; the browser's own fullscreen is used too when it allows it. Escape leaves either.
  const setFullscreen = (on: boolean) => {
    setFull(on);
    if (on) shell.current?.requestFullscreen?.().catch(() => {});
    else if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  };
  useEffect(() => {
    if (!full) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setFullscreen(false); };
    const onChange = () => { if (!document.fullscreenElement) setFull(false); };
    window.addEventListener("keydown", onKey);
    document.addEventListener("fullscreenchange", onChange);
    return () => { window.removeEventListener("keydown", onKey); document.removeEventListener("fullscreenchange", onChange); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [full]);

  const types = useMemo(() => [...new Set(graph.nodes.map(kind))].sort(), [graph]);
  const relCounts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const e of graph.edges) c[e.label] = (c[e.label] ?? 0) + 1;
    return c;
  }, [graph]);
  const toggle = (t: string) => setHidden((h) => { const n = new Set(h); if (n.has(t)) n.delete(t); else n.add(t); return n; });

  return (
    <>
      <PageHeader title="Knowledge graph">Start from a tender or company, then expand step by step. The graph shows a selected neighborhood, never the whole database.</PageHeader>
      <div ref={shell} className={full ? "fixed inset-0 z-[var(--z-modal)] bg-paper p-2" : ""}>
      <Panel className={full ? "flex h-full flex-col" : ""} bodyClass={full ? "flex min-h-0 flex-1 flex-col p-0" : "p-0"}>
        <div className="flex flex-wrap items-end gap-3 border-b border-rule p-3">
          <form className="relative min-w-[18rem] flex-1" onSubmit={(e) => { e.preventDefault(); setTerm(q.trim()); }}>
            <label className="label" htmlFor="gq">Find a starting node</label>
            <div className="mt-1 flex gap-2">
              <input id="gq" className="input" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tender or organization, e.g. firewall" />
              <button className="btn btn-primary" type="submit">Search</button>
            </div>
            {term && results.data && (
              <ul className="panel absolute z-[var(--z-dropdown)] mt-1 max-h-72 w-full overflow-auto p-1 text-sm" aria-label="Search results">
                {results.data.length === 0 && <li className="px-2 py-1.5 text-muted">No matches</li>}
                {results.data.map((r) => (
                  <li key={r.id}>
                    <button className="w-full rounded px-2 py-1.5 text-left hover:bg-paper-2"
                      onClick={() => { setTerm(""); setSp({ focus: r.id }); }}>
                      <span className="text-xs text-muted">{r.type}</span> · {r.label}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </form>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={labels} onChange={(e) => setLabels(e.target.checked)} /> Relationship labels</label>
          <button className="btn" disabled={!graph.nodes.length} onClick={() => { setGraph(EMPTY); setSelected(null); setSp({}); }}>Reset</button>
        </div>
        <div className={`grid ${COLS[`${+showFilters}${+showDetails}`]} ${full ? "min-h-0 flex-1 lg:grid-rows-[minmax(0,1fr)]" : "min-h-[620px]"}`}>
          <div className={`space-y-4 overflow-auto border-b border-rule p-3 text-sm lg:border-r lg:border-b-0 ${showFilters ? "" : "hidden"}`}
            data-testid="graph-filters">
            <fieldset>
              <legend className="label mb-1">Node types</legend>
              {types.length === 0 && <p className="text-xs text-muted">Shown once a graph is loaded.</p>}
              {types.map((t) => (
                <label key={t} className="flex items-center gap-2 py-0.5">
                  <input type="checkbox" checked={!hidden.has(t)} onChange={() => toggle(t)} />{t}
                  <span className="fig ml-auto text-xs text-muted">{graph.nodes.filter((n) => kind(n) === t).length}</span>
                </label>
              ))}
            </fieldset>
            <div>
              <p className="label mb-1">Relationships</p>
              <ul className="space-y-0.5 text-xs">
                {Object.entries(relCounts).map(([k, v]) => <li key={k} className="flex justify-between"><span>{k}</span><span className="fig text-muted">{v}</span></li>)}
              </ul>
            </div>
            <p className="text-xs text-muted">{graph.nodes.length} of at most {max} nodes. Double-click a node to expand it, and again to collapse it.</p>
          </div>
          <div className={`relative ${full ? "min-h-[320px]" : "min-h-[520px]"}`}>
            {error ? <div className="p-3"><ErrorNote error={error} /></div> : !graph.nodes.length ? (
              <div className="p-4">
                {loading ? <div className="skeleton h-40" /> : (
                  <Empty title="Nothing to show yet">Search for a tender or organization above to load its neighborhood.</Empty>
                )}
              </div>
            ) : (
              <GraphView graph={graph} selected={selected?.id} onSelect={setSelected} hiddenTypes={hidden} showEdgeLabels={labels}
                height="100%" onExpand={(n) => toggleNode(n.id)} centerOn={focus} toolbar={<>
                  {loading && <span className="text-xs text-muted">Loading…</span>}
                  <button className="btn btn-sm" onClick={() => setShowFilters((v) => !v)} aria-pressed={!showFilters}>
                    {showFilters ? "Hide filters" : "Show filters"}</button>
                  <button className="btn btn-sm" onClick={() => setShowDetails((v) => !v)} aria-pressed={!showDetails}>
                    {showDetails ? "Hide details" : "Show details"}</button>
                  <button className="btn btn-sm" onClick={() => setFullscreen(!full)} aria-pressed={full}
                    title={full ? "Leave fullscreen (Esc)" : "Fill the screen with the graph"}>{full ? "Exit fullscreen" : "Fullscreen"}</button>
                </>} />
            )}
          </div>
          <div className={`overflow-auto border-t border-rule p-3 lg:border-t-0 lg:border-l ${showDetails ? "" : "hidden"}`}
            data-testid="graph-details">
            {selected ? <NodeDetails node={selected} onExpand={(n) => expand(n.id)}
              onCollapse={expanded.has(selected.id) ? (n) => collapse(n.id) : undefined} /> : (
              <div className="space-y-2 text-sm text-muted">
                <p>Select a node to see its properties and source.</p>
                {schema.data && <p className="text-xs">{schema.data.labels.length} node types and {schema.data.relationships.length} relationship types in the ontology.</p>}
              </div>
            )}
          </div>
        </div>
      </Panel>
      </div>
    </>
  );
}
