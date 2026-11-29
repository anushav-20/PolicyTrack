import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/hooks";
import { Alert, Button, Card } from "../components/ui";

interface Prefs { email_status_changes: boolean; email_weekly_summary: boolean; in_app: boolean; only_high_priority: boolean }
const OPTIONS: [keyof Prefs, string, string][] = [
  ["in_app", "In-app notifications", "Show updates in the bell menu."],
  ["email_status_changes", "Email me when a tracked bill changes status", "Sent as soon as the status feed reports a change."],
  ["email_weekly_summary", "Weekly activity summary", "Every Monday: updates on watched bills and your assignments."],
  ["only_high_priority", "Only notify me about high-priority bills", "Status-change alerts are limited to bills marked high priority."],
];

export default function Settings() {
  const { can } = useAuth();
  const [prefs, setPrefs] = useState<Prefs | null>(null);
  const [saved, setSaved] = useState(false);
  const outbox = useApi<{ id: number; to_email: string; subject: string; kind: string; sent_at: string | null; error: string | null; created_at: string }[]>(
    can("admin") ? "/api/admin/email-outbox" : null);

  useEffect(() => {
    api<Prefs>("/api/me/notification-preferences").then(setPrefs);
  }, []);

  async function save() {
    await api("/api/me/notification-preferences", { method: "PUT", body: JSON.stringify(prefs) });
    setSaved(true);
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Notification preferences">
        {prefs && (
          <fieldset className="space-y-3">
            <legend className="sr-only">Notification preferences</legend>
            {OPTIONS.map(([key, title, hint]) => (
              <label key={key} className="flex gap-3 rounded-lg border border-slate-200 p-3">
                <input type="checkbox" className="mt-0.5 h-5 w-5 accent-emerald-700" checked={prefs[key]}
                  onChange={(e) => { setPrefs({ ...prefs, [key]: e.target.checked }); setSaved(false); }} />
                <span><span className="block text-sm font-medium">{title}</span><span className="text-xs text-slate-500">{hint}</span></span>
              </label>
            ))}
            <Button onClick={save}>Save preferences</Button>
            {saved && <Alert kind="success">Preferences saved.</Alert>}
          </fieldset>
        )}
      </Card>
      {can("admin") && (
        <Card title="Recent emails to your team">
          <ul className="space-y-2 text-sm">
            {outbox.data?.map((m) => (
              <li key={m.id} className="border-b border-slate-100 pb-2">
                <p className="font-medium">{m.subject}</p>
                <p className="text-xs text-slate-500">{m.to_email} · {new Date(m.created_at).toLocaleString()} · {m.sent_at ? "delivered" : m.error ?? "queued"}</p>
              </li>
            ))}
            {!outbox.data?.length && <li className="text-slate-500">No emails yet.</li>}
          </ul>
        </Card>
      )}
    </div>
  );
}
