import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { schemeTableau10 } from "d3-scale-chromatic";
import { api, label, type Watchlist } from "../lib/api";
import { useApi } from "../lib/hooks";
import { StatusBadge } from "../components/Layout";
import { Button, Card, Empty, Spinner, inputClass } from "../components/ui";

type WidgetType = "kpis" | "by_status" | "by_state" | "by_category" | "my_assignments" | "recent_activity" | "upcoming_reminders" | "recently_updated";
interface Widget { type: WidgetType; chart?: "bar" | "pie"; watchlist_id?: number; title?: string }

const CATALOG: { type: WidgetType; name: string; chart?: boolean }[] = [
  { type: "kpis", name: "Key numbers" },
  { type: "by_status", name: "Bills by status", chart: true },
  { type: "by_state", name: "Bills by state", chart: true },
  { type: "by_category", name: "Bills by category", chart: true },
  { type: "my_assignments", name: "My assignments" },
  { type: "recently_updated", name: "Recently updated bills" },
  { type: "recent_activity", name: "Team activity" },
];
const GROUP: Partial<Record<WidgetType, string>> = { by_status: "status", by_state: "state", by_category: "category" };

export default function Dashboard() {
  const [widgets, setWidgets] = useState<Widget[] | null>(null);
  const [editing, setEditing] = useState(false);
  const { data: lists } = useApi<Watchlist[]>("/api/watchlists");

  useEffect(() => {
    api<{ widgets: Widget[] }>("/api/dashboard").then((d) => setWidgets(d.widgets));
  }, []);

  async function save(next: Widget[]) {
    setWidgets(next);
    await api("/api/dashboard", { method: "PUT", body: JSON.stringify({ widgets: next }) });
  }
  const move = (i: number, d: number) => {
    const next = [...widgets!];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    save(next);
  };

  if (!widgets) return <Spinner />;
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold">Dashboard</h1>
        <Button variant="secondary" onClick={() => setEditing(!editing)}>{editing ? "Done" : "Customize"}</Button>
      </div>
      {editing && (
        <Card title="Add a widget">
          <div className="flex flex-wrap gap-2">
            {CATALOG.map((c) => (
              <Button key={c.type} variant="secondary" disabled={widgets.length >= 12}
                onClick={() => save([...widgets, { type: c.type, ...(c.chart ? { chart: "bar" as const } : {}) }])}>+ {c.name}</Button>
            ))}
          </div>
        </Card>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        {widgets.map((w, i) => (
          <div key={i} className={w.type === "kpis" ? "md:col-span-2" : ""}>
            <WidgetView widget={w} lists={lists ?? []} />
            {editing && (
              <div className="mt-1 flex flex-wrap items-center gap-2 text-sm">
                <Button variant="secondary" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up">↑</Button>
                <Button variant="secondary" disabled={i === widgets.length - 1} onClick={() => move(i, 1)} aria-label="Move down">↓</Button>
                {GROUP[w.type] && (
                  <>
                    <select aria-label="Chart type" className={`${inputClass} w-28`} value={w.chart ?? "bar"}
                      onChange={(e) => save(widgets.map((x, j) => (j === i ? { ...x, chart: e.target.value as "bar" | "pie" } : x)))}>
                      <option value="bar">Bar</option><option value="pie">Pie</option>
                    </select>
                    <select aria-label="Watchlist" className={`${inputClass} w-48`} value={w.watchlist_id ?? ""}
                      onChange={(e) => save(widgets.map((x, j) => (j === i ? { ...x, watchlist_id: e.target.value ? Number(e.target.value) : undefined } : x)))}>
                      <option value="">All watchlists</option>
                      {lists?.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
                    </select>
                  </>
                )}
                <Button variant="danger" onClick={() => save(widgets.filter((_, j) => j !== i))}>Remove</Button>
              </div>
            )}
          </div>
        ))}
      </div>
      {!widgets.length && <Card><Empty>Your dashboard is empty. Choose “Customize” to add widgets.</Empty></Card>}
    </div>
  );
}

function WidgetView({ widget, lists }: { widget: Widget; lists: Watchlist[] }) {
  const name = CATALOG.find((c) => c.type === widget.type)?.name ?? widget.type;
  const scope = widget.watchlist_id ? ` · ${lists.find((l) => l.id === widget.watchlist_id)?.name ?? ""}` : "";
  switch (widget.type) {
    case "kpis": return <Kpis />;
    case "by_status": case "by_state": case "by_category":
      return <ChartWidget title={`${name}${scope}`} group={GROUP[widget.type]!} chart={widget.chart ?? "bar"} watchlist={widget.watchlist_id} />;
    case "my_assignments": return <Assignments />;
    case "recently_updated": return <Recent />;
    case "recent_activity": return <Activity />;
    default: return <Card title={name}><Empty>Not available.</Empty></Card>;
  }
}

function Kpis() {
  const { data } = useApi<Record<string, number>>("/api/stats/kpis");
  const items = [["tracked_bills", "Tracked bills"], ["watchlists", "Watchlists"], ["enacted", "Signed into law"], ["my_assignments", "Assigned to me"], ["unread", "Unread notifications"]];
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
      {items.map(([k, l]) => (
        <div key={k} className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
          <dt className="text-xs text-slate-500">{l}</dt><dd className="text-2xl font-semibold">{data?.[k] ?? "–"}</dd>
        </div>
      ))}
    </dl>
  );
}

function ChartWidget({ title, group, chart, watchlist }: { title: string; group: string; chart: "bar" | "pie"; watchlist?: number }) {
  const { data } = useApi<{ key: string; count: number }[]>(`/api/stats?group_by=${group}${watchlist ? `&watchlist_id=${watchlist}` : ""}`);
  const rows = (data ?? []).map((d) => ({ ...d, name: group === "state" ? d.key : label(d.key) }));
  return (
    <Card title={title}>
      {!rows.length ? <Empty>No tracked bills yet.</Empty> : (
        <ResponsiveContainer width="100%" height={240}>
          {chart === "pie" ? (
            <PieChart>
              <Pie data={rows} dataKey="count" nameKey="name" outerRadius={80} label>
                {rows.map((_, i) => <Cell key={i} fill={schemeTableau10[i % 10]} />)}
              </Pie>
              <Tooltip /><Legend />
            </PieChart>
          ) : (
            <BarChart data={rows}>
              <XAxis dataKey="name" tick={{ fontSize: 11 }} interval={0} angle={rows.length > 4 ? -20 : 0} textAnchor={rows.length > 4 ? "end" : "middle"} height={50} />
              <YAxis allowDecimals={false} width={30} /><Tooltip />
              <Bar dataKey="count" fill="#047857" radius={[4, 4, 0, 0]} />
            </BarChart>
          )}
        </ResponsiveContainer>
      )}
    </Card>
  );
}

function Assignments() {
  const { data } = useApi<{ id: number; state: string; number: string; title: string; status: string; due_date: string | null }[]>("/api/me/assignments");
  return (
    <Card title="My assignments">
      {data?.length ? (
        <ul className="divide-y divide-slate-100 text-sm">
          {data.map((a) => (
            <li key={a.id} className="flex items-start justify-between gap-2 py-2">
              <Link className="text-emerald-800 hover:underline" to={`/bills/${a.id}`}>{a.state} {a.number} · {a.title}</Link>
              <span className="whitespace-nowrap text-xs text-slate-500">{a.due_date ? `due ${a.due_date}` : ""}</span>
            </li>
          ))}
        </ul>
      ) : <Empty>Nothing assigned to you.</Empty>}
    </Card>
  );
}

function Recent() {
  const { data } = useApi<{ id: number; state: string; number: string; title: string; status: string; updated_at: string }[]>("/api/stats/recently-updated");
  return (
    <Card title="Recently updated bills">
      {data?.length ? (
        <ul className="divide-y divide-slate-100 text-sm">
          {data.map((b) => (
            <li key={b.id} className="flex items-start justify-between gap-2 py-2">
              <Link className="text-emerald-800 hover:underline" to={`/bills/${b.id}`}>{b.state} {b.number} · {b.title}</Link>
              <StatusBadge status={b.status} />
            </li>
          ))}
        </ul>
      ) : <Empty>No tracked bills yet.</Empty>}
    </Card>
  );
}

export function Activity({ limit = 10 }: { limit?: number }) {
  const { data } = useApi<{ id: number; action: string; entity: string; actor: string; bill: string | null; created_at: string }[]>(`/api/activity?limit=${limit}`);
  return (
    <Card title="Team activity">
      {data?.length ? (
        <ul className="space-y-1.5 text-sm">
          {data.map((a) => (
            <li key={a.id} className="flex justify-between gap-2">
              <span><strong>{a.actor}</strong> {a.action.replace(/_/g, " ")} {a.bill ?? a.entity}</span>
              <time className="whitespace-nowrap text-xs text-slate-500">{new Date(a.created_at).toLocaleDateString()}</time>
            </li>
          ))}
        </ul>
      ) : <Empty>No activity yet.</Empty>}
    </Card>
  );
}
