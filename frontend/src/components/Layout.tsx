import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { api, post } from "../lib/api";
import { useAuth } from "../lib/auth";

const NAV = [
  { to: "/", label: "Dashboard" },
  { to: "/bills", label: "Bills" },
  { to: "/watchlists", label: "Watchlists" },
  { to: "/activity", label: "Activity" },
  { to: "/team", label: "Team" },
  { to: "/settings", label: "Notifications" },
];

interface Notice { id: number; kind: string; bill_id: number | null; message: string; read_at: string | null; created_at: string }

function Bell() {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Notice[]>([]);
  const ref = useRef<HTMLDivElement>(null);
  const load = () => api<Notice[]>("/api/notifications").then(setItems).catch(() => undefined);

  useEffect(() => {
    load();
    const t = setInterval(load, 30_000);  // light polling; a websocket would replace this in production
    return () => clearInterval(t);
  }, []);
  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("click", close);
    return () => document.removeEventListener("click", close);
  }, []);

  const unread = items.filter((n) => !n.read_at).length;
  return (
    <div ref={ref} className="relative">
      <button aria-label={`Notifications, ${unread} unread`} aria-expanded={open} onClick={() => setOpen(!open)}
        className="relative rounded-lg p-2 hover:bg-slate-100">
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10 21h4" /></svg>
        {unread > 0 && <span className="absolute -right-0.5 -top-0.5 rounded-full bg-red-600 px-1.5 text-[10px] font-bold text-white">{unread}</span>}
      </button>
      {open && (
        <div className="absolute right-0 z-[1100] mt-2 w-80 max-w-[90vw] rounded-xl border border-slate-200 bg-white p-2 shadow-xl">
          <div className="flex items-center justify-between px-2 py-1">
            <span className="text-sm font-semibold">Notifications</span>
            {unread > 0 && <button className="text-xs text-emerald-700 underline" onClick={async () => { await post("/api/notifications/read", null); load(); }}>Mark all read</button>}
          </div>
          <ul className="max-h-96 overflow-auto">
            {items.length ? items.map((n) => (
              <li key={n.id}>
                <Link to={n.bill_id ? `/bills/${n.bill_id}` : "/"} onClick={() => setOpen(false)}
                  className={`block rounded-lg px-2 py-2 text-sm hover:bg-slate-50 ${n.read_at ? "text-slate-500" : "font-medium"}`}>
                  {n.message}
                  <span className="block text-xs font-normal text-slate-400">{new Date(n.created_at).toLocaleString()}</span>
                </Link>
              </li>
            )) : <li className="px-2 py-4 text-center text-sm text-slate-500">You're all caught up.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}

export default function Layout() {
  const { me, signOut } = useAuth();
  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-[2000] focus:bg-white focus:p-2">Skip to content</a>
      <header className="sticky top-0 z-[1000] border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center gap-2 px-4 py-2">
          <Link to="/" className="flex items-center gap-2 font-bold text-emerald-800"><img src="/favicon.svg" alt="" className="h-7 w-7" />PolicyTrack</Link>
          <div className="ml-auto flex items-center gap-1 text-sm">
            <span className="hidden text-slate-600 md:inline">{me?.org_name} · <span className="capitalize">{me?.role}</span></span>
            <Bell />
            <button onClick={signOut} className="rounded-lg px-3 py-2 text-slate-600 hover:bg-slate-100">Sign out</button>
          </div>
        </div>
        <nav aria-label="Main" className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-2 pb-1">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"}
              className={({ isActive }) => `whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium ${isActive ? "bg-emerald-50 text-emerald-800" : "text-slate-600 hover:bg-slate-100"}`}>
              {n.label}
            </NavLink>
          ))}
        </nav>
      </header>
      <main id="main" className="mx-auto max-w-7xl px-3 py-4 sm:px-4"><Outlet /></main>
    </div>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const style: Record<string, string> = {
    introduced: "bg-slate-100 text-slate-700", in_committee: "bg-amber-100 text-amber-800", passed_chamber: "bg-sky-100 text-sky-800",
    passed_legislature: "bg-indigo-100 text-indigo-800", signed: "bg-emerald-100 text-emerald-800", vetoed: "bg-red-100 text-red-800",
    failed: "bg-red-50 text-red-700",
  };
  return <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${style[status] ?? "bg-slate-100"}`}>{status.replace(/_/g, " ")}</span>;
}

export function PriorityBadge({ priority }: { priority: string }) {
  const style = { high: "bg-red-100 text-red-800", medium: "bg-amber-100 text-amber-800", low: "bg-slate-100 text-slate-600" }[priority];
  return <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${style}`}>{priority}</span>;
}
