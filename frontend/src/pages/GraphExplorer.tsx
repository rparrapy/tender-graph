import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { api, nodePath, type S } from "../api/client";
import { GraphView, NodeDetails, type Graph } from "../components/GraphView";
import { Empty, ErrorNote, PageHeader, Panel } from "../components/ui";

const EMPTY: Graph = { nodes: [], edges: [], truncated: false, highlightedNodeIds: [], evidence_nodes: {} };

function merge(a: Graph, b: Graph, max: number): Graph {
  const nodes = new Map(a.nodes.map((n) => [n.id, n]));
  let truncated = a.truncated || b.truncated;
  for (const n of b.nodes) {
    if (nodes.has(n.id)) continue;
    if (nodes.size >= max) { truncated = true; continue; }
    nodes.set(n.id, n);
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
      setGraph((cur) => (reset ? merge(EMPTY, g, max) : merge(cur, g, max)));
      if (reset) setSelected(g.nodes.find((n) => n.id === id) ?? null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (focus) expand(focus, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus]);

  const types = useMemo(() => [...new Set(graph.nodes.map((n) => n.type))].sort(), [graph]);
  const relCounts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const e of graph.edges) c[e.label] = (c[e.label] ?? 0) + 1;
    return c;
  }, [graph]);
  const toggle = (t: string) => setHidden((h) => { const n = new Set(h); if (n.has(t)) n.delete(t); else n.add(t); return n; });

  return (
    <>
      <PageHeader title="Knowledge graph">Start from a tender or company, then expand step by step. The graph shows a selected neighborhood, never the whole database.</PageHeader>
      <Panel bodyClass="p-0">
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
        <div className="grid min-h-[620px] lg:grid-cols-[13rem_minmax(0,1fr)_19rem]">
          <div className="space-y-4 border-b border-rule p-3 text-sm lg:border-r lg:border-b-0">
            <fieldset>
              <legend className="label mb-1">Node types</legend>
              {types.length === 0 && <p className="text-xs text-muted">Shown once a graph is loaded.</p>}
              {types.map((t) => (
                <label key={t} className="flex items-center gap-2 py-0.5">
                  <input type="checkbox" checked={!hidden.has(t)} onChange={() => toggle(t)} />{t}
                  <span className="fig ml-auto text-xs text-muted">{graph.nodes.filter((n) => n.type === t).length}</span>
                </label>
              ))}
            </fieldset>
            <div>
              <p className="label mb-1">Relationships</p>
              <ul className="space-y-0.5 text-xs">
                {Object.entries(relCounts).map(([k, v]) => <li key={k} className="flex justify-between"><span>{k}</span><span className="fig text-muted">{v}</span></li>)}
              </ul>
            </div>
            <p className="text-xs text-muted">{graph.nodes.length} of at most {max} nodes. Double-click a node to expand it.</p>
          </div>
          <div className="relative min-h-[520px]">
            {error ? <div className="p-3"><ErrorNote error={error} /></div> : !graph.nodes.length ? (
              <div className="p-4">
                {loading ? <div className="skeleton h-40" /> : (
                  <Empty title="Nothing to show yet">Search for a tender or organization above to load its neighborhood.</Empty>
                )}
              </div>
            ) : (
              <GraphView graph={graph} selected={selected?.id} onSelect={setSelected} hiddenTypes={hidden} showEdgeLabels={labels}
                height="100%" onExpand={(n) => expand(n.id)} toolbar={loading ? <span className="text-xs text-muted">Loading…</span> : null} />
            )}
          </div>
          <div className="border-t border-rule p-3 lg:border-t-0 lg:border-l">
            {selected ? <NodeDetails node={selected} onExpand={(n) => expand(n.id)} /> : (
              <div className="space-y-2 text-sm text-muted">
                <p>Select a node to see its properties and source.</p>
                {schema.data && <p className="text-xs">{schema.data.labels.length} node types and {schema.data.relationships.length} relationship types in the ontology.</p>}
              </div>
            )}
          </div>
        </div>
      </Panel>
    </>
  );
}
