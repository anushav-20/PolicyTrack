import { useEffect, useState, type FormEvent } from "react";
import { useParams } from "react-router-dom";
import { api, label, post, type Watchlist } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/hooks";
import { PriorityBadge, StatusBadge } from "../components/Layout";
import { Alert, Button, Card, Empty, Field, Spinner, inputClass } from "../components/ui";

interface Detail {
  id: number; state: string; number: string; title: string; summary: string; category: string; status: string; introduced_on: string;
  sponsors: { name: string; party: string; is_primary: boolean }[];
  history: { event_date: string; status: string; description: string }[];
  votes: { vote_date: string; chamber: string; yes: number; no: number; passed: boolean }[];
  watchlists: { id: number; name: string; priority: string; position: string | null }[];
  comments: { id: number; body: string; created_at: string; author: string; user_id: number }[];
  note: { body: string; updated_at: string; updated_by: string } | null;
  assignment: { assignee_id: number; assignee: string; due_date: string | null } | null;
  my_reminders: { id: number; remind_at: string; note: string; sent_at: string | null }[];
  can_edit: boolean;
}
interface Member { id: number; full_name: string; role: string }

export default function BillDetail() {
  const { id } = useParams();
  const { me, can } = useAuth();
  const { data: bill, reload } = useApi<Detail>(`/api/bills/${id}`);
  const { data: members } = useApi<Member[]>("/api/team/members");
  const { data: lists } = useApi<Watchlist[]>("/api/watchlists");
  const [comment, setComment] = useState("");
  const [note, setNote] = useState("");
  const [assign, setAssign] = useState({ assignee_id: "", due_date: "" });
  const [watch, setWatch] = useState({ list: "", priority: "medium", position: "monitor" });
  const [reminder, setReminder] = useState({ remind_at: "", note: "" });
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);

  useEffect(() => {
    if (!bill) return;
    setNote(bill.note?.body ?? "");
    setAssign({ assignee_id: String(bill.assignment?.assignee_id ?? ""), due_date: bill.assignment?.due_date ?? "" });
  }, [bill]);

  const run = async (fn: () => Promise<unknown>, ok?: string) => {
    setError(null);
    setSaved(null);
    try {
      await fn();
      if (ok) setSaved(ok);
      reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  if (!bill) return <Spinner />;
  const editable = can("member");

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_360px]">
      <div className="space-y-4">
        <Card title={`${bill.state} ${bill.number} · ${bill.title}`} actions={<StatusBadge status={bill.status} />}>
          <p className="text-sm text-slate-700">{bill.summary}</p>
          <p className="mt-2 text-xs text-slate-500">{label(bill.category)} · introduced {bill.introduced_on} · Sponsors: {bill.sponsors.map((s) => `${s.name} (${s.party})`).join(", ")}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {bill.watchlists.map((w) => (
              <span key={w.id} className="flex items-center gap-1 rounded-lg bg-slate-100 px-2 py-1 text-xs">
                {w.name} <PriorityBadge priority={w.priority} /> {w.position && <span className="capitalize text-slate-600">{w.position}</span>}
              </span>
            ))}
          </div>
        </Card>

        {error && <Alert>{error}</Alert>}
        {saved && <Alert kind="success">{saved}</Alert>}

        <Card title="Team discussion">
          <ul className="mb-3 space-y-2">
            {bill.comments.map((c) => (
              <li key={c.id} className="rounded-lg bg-slate-50 p-3 text-sm">
                <p className="whitespace-pre-wrap">{c.body}</p>
                <p className="mt-1 flex justify-between text-xs text-slate-500">
                  <span>{c.author} · {new Date(c.created_at).toLocaleString()}</span>
                  {(c.user_id === me?.id || can("admin")) && (
                    <button className="hover:text-red-600" onClick={() => run(() => api(`/api/comments/${c.id}`, { method: "DELETE" }))}>Delete</button>
                  )}
                </p>
              </li>
            ))}
            {!bill.comments.length && <Empty>No comments yet.</Empty>}
          </ul>
          {editable && (
            <form onSubmit={(e: FormEvent) => { e.preventDefault(); run(() => post(`/api/bills/${id}/comments`, { body: comment })).then(() => setComment("")); }} className="space-y-2">
              <textarea required rows={2} className={inputClass} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Add a comment for your team" aria-label="Comment" />
              <Button type="submit">Comment</Button>
            </form>
          )}
        </Card>

        <Card title="Internal notes" actions={bill.note && <span className="text-xs text-slate-500">Last edited by {bill.note.updated_by}</span>}>
          <textarea rows={6} className={inputClass} value={note} onChange={(e) => setNote(e.target.value)} readOnly={!editable}
            placeholder={editable ? "Talking points, strategy, contacts… visible only to your organization" : "No notes"} aria-label="Internal notes" />
          {editable && <Button className="mt-2" onClick={() => run(() => api(`/api/bills/${id}/note`, { method: "PUT", body: JSON.stringify({ body: note }) }), "Notes saved.")}>Save notes</Button>}
        </Card>

        <Card title="History">
          <ol className="relative ml-2 border-l-2 border-emerald-100">
            {bill.history.map((h, i) => (
              <li key={i} className="mb-3 ml-4">
                <span className="absolute -left-[7px] mt-1.5 h-3 w-3 rounded-full bg-emerald-600" aria-hidden />
                <time className="text-xs text-slate-500">{h.event_date}</time>
                <p className="text-sm">{h.description}</p>
              </li>
            ))}
          </ol>
          {bill.votes.length > 0 && (
            <table className="mt-2 w-full text-sm">
              <caption className="mb-1 text-left text-xs font-semibold uppercase text-slate-500">Votes</caption>
              <tbody>{bill.votes.map((v, i) => (
                <tr key={i} className="border-t border-slate-100"><td className="py-1">{v.vote_date}</td><td>{v.chamber}</td><td>{v.yes}–{v.no}</td>
                  <td className={v.passed ? "text-emerald-700" : "text-red-700"}>{v.passed ? "Passed" : "Failed"}</td></tr>
              ))}</tbody>
            </table>
          )}
        </Card>
      </div>

      <aside className="space-y-4">
        {editable && (
          <Card title="Add to watchlist">
            <div className="space-y-2">
              <select aria-label="Watchlist" className={inputClass} value={watch.list} onChange={(e) => setWatch({ ...watch, list: e.target.value })}>
                <option value="">Choose watchlist…</option>
                {lists?.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
              </select>
              <div className="grid grid-cols-2 gap-2">
                <select aria-label="Priority" className={inputClass} value={watch.priority} onChange={(e) => setWatch({ ...watch, priority: e.target.value })}>
                  {["high", "medium", "low"].map((p) => <option key={p}>{p}</option>)}
                </select>
                <select aria-label="Position" className={inputClass} value={watch.position} onChange={(e) => setWatch({ ...watch, position: e.target.value })}>
                  {["support", "oppose", "monitor"].map((p) => <option key={p}>{p}</option>)}
                </select>
              </div>
              <Button disabled={!watch.list} onClick={() => run(() => post(`/api/watchlists/${watch.list}/items`, { bill_id: Number(id), priority: watch.priority, position: watch.position }), "Added to watchlist.")}>Save</Button>
            </div>
          </Card>
        )}

        <Card title="Assignment">
          {bill.assignment ? <p className="mb-2 text-sm">Assigned to <strong>{bill.assignment.assignee}</strong>{bill.assignment.due_date && ` · due ${bill.assignment.due_date}`}</p> : <p className="mb-2 text-sm text-slate-500">Unassigned</p>}
          {editable && (
            <div className="space-y-2">
              <select aria-label="Assignee" className={inputClass} value={assign.assignee_id} onChange={(e) => setAssign({ ...assign, assignee_id: e.target.value })}>
                <option value="">Choose teammate…</option>
                {members?.filter((m) => m.role !== "viewer").map((m) => <option key={m.id} value={m.id}>{m.full_name}</option>)}
              </select>
              <Field label="Due date"><input type="date" className={inputClass} value={assign.due_date} onChange={(e) => setAssign({ ...assign, due_date: e.target.value })} /></Field>
              <div className="flex gap-2">
                <Button disabled={!assign.assignee_id} onClick={() => run(() => api(`/api/bills/${id}/assignment`, { method: "PUT", body: JSON.stringify({ assignee_id: Number(assign.assignee_id), due_date: assign.due_date || null }) }), "Assignment saved; your teammate was notified.")}>Assign</Button>
                {bill.assignment && <Button variant="secondary" onClick={() => run(() => api(`/api/bills/${id}/assignment`, { method: "DELETE" }))}>Unassign</Button>}
              </div>
            </div>
          )}
        </Card>

        <Card title="My reminders">
          <ul className="mb-3 space-y-1 text-sm">
            {bill.my_reminders.map((r) => (
              <li key={r.id} className="flex justify-between gap-2">
                <span className={r.sent_at ? "text-slate-400 line-through" : ""}>{new Date(r.remind_at).toLocaleString()} – {r.note}</span>
                <button aria-label="Delete reminder" className="text-xs text-slate-400 hover:text-red-600" onClick={() => run(() => api(`/api/reminders/${r.id}`, { method: "DELETE" }))}>✕</button>
              </li>
            ))}
            {!bill.my_reminders.length && <li className="text-slate-500">No reminders.</li>}
          </ul>
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); run(() => post(`/api/bills/${id}/reminders`, { remind_at: new Date(reminder.remind_at).toISOString(), note: reminder.note }), "Reminder set.").then(() => setReminder({ remind_at: "", note: "" })); }}>
            <input required type="datetime-local" className={inputClass} value={reminder.remind_at} onChange={(e) => setReminder({ ...reminder, remind_at: e.target.value })} aria-label="Remind at" />
            <input required className={inputClass} placeholder="e.g. Testify at hearing" value={reminder.note} onChange={(e) => setReminder({ ...reminder, note: e.target.value })} aria-label="Reminder note" />
            <Button type="submit" variant="secondary">Add reminder</Button>
          </form>
        </Card>
      </aside>
    </div>
  );
}
