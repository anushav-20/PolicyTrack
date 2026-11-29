import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api, download, label, post, type Watchlist } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/hooks";
import { PriorityBadge, StatusBadge } from "../components/Layout";
import { Alert, Button, Card, Empty, Field, Spinner, inputClass } from "../components/ui";

export default function Watchlists() {
  const { can } = useAuth();
  const lists = useApi<Watchlist[]>("/api/watchlists");
  const [form, setForm] = useState({ name: "", description: "" });
  const [error, setError] = useState<string | null>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    try {
      await post("/api/watchlists", form);
      setForm({ name: "", description: "" });
      lists.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
      <div className="grid gap-3 sm:grid-cols-2">
        {lists.data?.map((l) => (
          <Link key={l.id} to={`/watchlists/${l.id}`} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-emerald-400">
            <h2 className="font-semibold text-emerald-900">{l.name}</h2>
            <p className="text-sm text-slate-600">{l.description}</p>
            <p className="mt-2 text-xs text-slate-500">{l.bills} bills · {l.high_priority} high priority</p>
          </Link>
        ))}
        {lists.data && !lists.data.length && <Card><Empty>No watchlists yet.</Empty></Card>}
      </div>
      {can("member") && (
        <Card title="New watchlist">
          <form onSubmit={create} className="space-y-3">
            <Field label="Name"><input required className={inputClass} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Description"><textarea rows={2} className={inputClass} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
            {error && <Alert>{error}</Alert>}
            <Button type="submit">Create</Button>
          </form>
        </Card>
      )}
    </div>
  );
}

interface Item { id: number; state: string; number: string; title: string; category: string; status: string; priority: string; position: string | null; assignee: string | null }

export function WatchlistDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const { data, reload } = useApi<{ id: number; name: string; description: string | null; items: Item[] }>(`/api/watchlists/${id}`);
  if (!data) return <Spinner />;
  const safe = data.name.replace(/[^\w-]+/g, "_");
  return (
    <Card title={data.name} actions={
      <div className="flex gap-2">
        <Button variant="secondary" onClick={() => download(`/api/watchlists/${id}/export.csv`, `${safe}.csv`)}>Export CSV</Button>
        <Button variant="secondary" onClick={() => download(`/api/watchlists/${id}/export.pdf`, `${safe}.pdf`)}>Export PDF</Button>
      </div>
    }>
      {data.description && <p className="mb-3 text-sm text-slate-600">{data.description}</p>}
      {data.items.length ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-sm">
            <thead><tr className="border-b text-left text-slate-500"><th className="py-2">Bill</th><th>Status</th><th>Priority</th><th>Position</th><th>Assignee</th><th /></tr></thead>
            <tbody>
              {data.items.map((b) => (
                <tr key={b.id} className="border-b border-slate-100">
                  <td className="py-2"><Link to={`/bills/${b.id}`} className="text-emerald-800 hover:underline">{b.state} {b.number} · {b.title}</Link>
                    <div className="text-xs text-slate-500">{label(b.category)}</div></td>
                  <td><StatusBadge status={b.status} /></td>
                  <td><PriorityBadge priority={b.priority} /></td>
                  <td className="capitalize">{b.position ?? "–"}</td>
                  <td>{b.assignee ?? "–"}</td>
                  <td className="text-right">{can("member") && (
                    <button className="text-xs text-slate-500 hover:text-red-600" onClick={async () => { await api(`/api/watchlists/${id}/items/${b.id}`, { method: "DELETE" }); reload(); }}>Remove</button>
                  )}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <Empty>No bills yet. Add some from the <Link to="/bills" className="text-emerald-700 underline">bill search</Link>.</Empty>}
    </Card>
  );
}
