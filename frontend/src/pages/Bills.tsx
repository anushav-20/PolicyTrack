import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, label, post, type BillRow, type Watchlist } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/hooks";
import { StatusBadge } from "../components/Layout";
import { Alert, Button, Card, Empty, Field, Spinner, inputClass } from "../components/ui";

interface Facets { states: string[]; categories: string[]; statuses: string[] }
interface SavedFilter { id: number; name: string; shared: boolean; owner: string; user_id: number; filters: Record<string, unknown> }
const MULTI = ["state", "category", "status"] as const;
const PAGE = 25;

function MultiSelect({ name, options, values, onChange }: { name: string; options: string[]; values: string[]; onChange: (v: string[]) => void }) {
  return (
    <fieldset>
      <legend className="mb-1 text-sm font-medium text-slate-700">{label(name)}</legend>
      <div className="flex flex-wrap gap-1.5">
        {options.map((o) => {
          const on = values.includes(o);
          return (
            <button key={o} type="button" aria-pressed={on} onClick={() => onChange(on ? values.filter((v) => v !== o) : [...values, o])}
              className={`min-h-8 rounded-full border px-2.5 text-xs ${on ? "border-emerald-700 bg-emerald-700 text-white" : "border-slate-300 bg-white hover:bg-slate-50"}`}>
              {name === "state" ? o : label(o)}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

export default function Bills() {
  const { me, can } = useAuth();
  const [params, setParams] = useSearchParams();
  const { data: facets } = useApi<Facets>("/api/bills/facets");
  const filters = useApi<SavedFilter[]>("/api/filters");
  const { data: lists } = useApi<Watchlist[]>("/api/watchlists");
  const [q, setQ] = useState(params.get("q") ?? "");
  const [results, setResults] = useState<{ total: number; results: BillRow[] } | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const [target, setTarget] = useState("");
  const [filterName, setFilterName] = useState("");
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [tick, setTick] = useState(0);
  const page = Number(params.get("page") ?? 0);
  const values = (k: string) => params.getAll(k);

  useEffect(() => {
    const qs = new URLSearchParams(params);
    qs.delete("page");
    qs.set("limit", String(PAGE));
    qs.set("offset", String(page * PAGE));
    api<{ total: number; results: BillRow[] }>(`/api/bills?${qs}`).then(setResults);
  }, [params, page, tick]);

  const update = (key: string, vals: string[] | string | null) => {
    const next = new URLSearchParams(params);
    next.delete(key);
    next.delete("page");
    (Array.isArray(vals) ? vals : vals ? [vals] : []).forEach((v) => next.append(key, v));
    setParams(next);
  };

  const currentFilters = () => ({
    q: params.get("q") || null, state: values("state"), category: values("category"), status: values("status"),
    sponsor: params.get("sponsor") || null, watched_only: params.get("watched_only") === "true",
  });

  function applySaved(f: SavedFilter) {
    const next = new URLSearchParams();
    Object.entries(f.filters).forEach(([k, v]) => {
      if (Array.isArray(v)) v.forEach((x) => next.append(k, String(x)));
      else if (v !== null && v !== false && v !== undefined) next.set(k, String(v));
    });
    setQ(String(f.filters.q ?? ""));
    setParams(next);
  }

  async function saveFilter(shared: boolean) {
    try {
      await post("/api/filters", { name: filterName, filters: currentFilters(), shared });
      setFilterName("");
      filters.reload();
    } catch (e) {
      setMsg({ kind: "error", text: (e as Error).message });
    }
  }

  async function addToWatchlist() {
    try {
      for (const id of selected) await post(`/api/watchlists/${target}/items`, { bill_id: id, priority: "medium" });
      setMsg({ kind: "success", text: `Added ${selected.length} bill(s) to the watchlist.` });
      setSelected([]);
      setTick((t) => t + 1);
    } catch (e) {
      setMsg({ kind: "error", text: (e as Error).message });
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
      <aside className="space-y-4">
        <Card title="Filters">
          <form onSubmit={(e) => { e.preventDefault(); update("q", q); }} className="space-y-4">
            <Field label="Keyword or bill number"><input type="search" className={inputClass} value={q} onChange={(e) => setQ(e.target.value)} /></Field>
            {facets && MULTI.map((k) => (
              <MultiSelect key={k} name={k} options={facets[k === "state" ? "states" : k === "category" ? "categories" : "statuses"]}
                values={values(k)} onChange={(v) => update(k, v)} />
            ))}
            <Field label="Sponsor name"><input className={inputClass} defaultValue={params.get("sponsor") ?? ""} onBlur={(e) => update("sponsor", e.target.value)} /></Field>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="h-4 w-4 accent-emerald-700" checked={params.get("watched_only") === "true"}
                onChange={(e) => update("watched_only", e.target.checked ? "true" : null)} />
              Only bills on our watchlists
            </label>
            <div className="flex gap-2">
              <Button type="submit">Apply</Button>
              <Button type="button" variant="secondary" onClick={() => { setQ(""); setParams(new URLSearchParams()); }}>Reset</Button>
            </div>
          </form>
        </Card>
        <Card title="Saved filters">
          <ul className="mb-3 space-y-1 text-sm">
            {filters.data?.map((f) => (
              <li key={f.id} className="flex items-center gap-2">
                <button className="flex-1 truncate text-left text-emerald-700 hover:underline" onClick={() => applySaved(f)}>{f.name}</button>
                {f.shared && <span className="text-xs text-slate-500">team</span>}
                {f.user_id === me?.id && (
                  <button aria-label={`Delete ${f.name}`} className="text-xs text-slate-400 hover:text-red-600"
                    onClick={async () => { await api(`/api/filters/${f.id}`, { method: "DELETE" }); filters.reload(); }}>✕</button>
                )}
              </li>
            ))}
            {!filters.data?.length && <li className="text-slate-500">None yet.</li>}
          </ul>
          <div className="space-y-2">
            <input className={inputClass} placeholder="Name current filters" value={filterName} onChange={(e) => setFilterName(e.target.value)} aria-label="Filter name" />
            <div className="flex gap-2">
              <Button variant="secondary" disabled={!filterName} onClick={() => saveFilter(false)}>Save</Button>
              <Button variant="secondary" disabled={!filterName} onClick={() => saveFilter(true)}>Share with team</Button>
            </div>
          </div>
        </Card>
      </aside>

      <Card title={results ? `${results.total} bills` : "Bills"}>
        {can("member") && selected.length > 0 && (
          <div className="mb-3 flex flex-wrap items-center gap-2 rounded-lg bg-emerald-50 p-2 text-sm">
            <span>{selected.length} selected</span>
            <select aria-label="Watchlist" className={`${inputClass} w-56`} value={target} onChange={(e) => setTarget(e.target.value)}>
              <option value="">Choose watchlist…</option>
              {lists?.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select>
            <Button disabled={!target} onClick={addToWatchlist}>Add to watchlist</Button>
          </div>
        )}
        {msg && <div className="mb-3"><Alert kind={msg.kind}>{msg.text}</Alert></div>}
        {!results ? <Spinner /> : results.results.length ? (
          <>
            <ul className="divide-y divide-slate-100">
              {results.results.map((b) => (
                <li key={b.id} className="flex gap-3 py-3">
                  {can("member") && (
                    <input type="checkbox" className="mt-1 h-4 w-4 accent-emerald-700" aria-label={`Select ${b.state} ${b.number}`}
                      checked={selected.includes(b.id)} onChange={(e) => setSelected(e.target.checked ? [...selected, b.id] : selected.filter((x) => x !== b.id))} />
                  )}
                  <div className="min-w-0 flex-1">
                    <Link to={`/bills/${b.id}`} className="font-medium text-emerald-800 hover:underline">{b.state} {b.number} · {b.title}</Link>
                    <p className="text-xs text-slate-500">{label(b.category)} · {b.sponsors} · updated {new Date(b.updated_at).toLocaleDateString()}</p>
                  </div>
                  <div className="flex flex-col items-end gap-1">
                    <StatusBadge status={b.status} />
                    {b.watched && <span className="text-xs text-emerald-700">● watched</span>}
                  </div>
                </li>
              ))}
            </ul>
            <nav aria-label="Pagination" className="mt-3 flex items-center justify-between text-sm">
              <Button variant="secondary" disabled={page === 0} onClick={() => update("page", String(page - 1))}>Previous</Button>
              <span>Page {page + 1} of {Math.max(1, Math.ceil(results.total / PAGE))}</span>
              <Button variant="secondary" disabled={(page + 1) * PAGE >= results.total}
                onClick={() => { const n = new URLSearchParams(params); n.set("page", String(page + 1)); setParams(n); }}>Next</Button>
            </nav>
          </>
        ) : <Empty>No bills match these filters.</Empty>}
      </Card>
    </div>
  );
}
