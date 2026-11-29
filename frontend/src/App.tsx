import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes, useNavigate, useSearchParams } from "react-router-dom";
import { post } from "./lib/api";
import { AuthProvider, useAuth } from "./lib/auth";
import Layout from "./components/Layout";
import { Alert, Spinner } from "./components/ui";
import Login from "./pages/Login";
import Dashboard, { Activity } from "./pages/Dashboard";
import Bills from "./pages/Bills";
import BillDetail from "./pages/BillDetail";
import Watchlists, { WatchlistDetail } from "./pages/Watchlists";
import Team from "./pages/Team";
import Settings from "./pages/Settings";

function AcceptInvite() {
  const [params] = useSearchParams();
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    post<{ access_token: string }>("/api/team/invitations/accept", { token: params.get("token") })
      .then((r) => signIn(r.access_token)).then(() => navigate("/")).catch((e: Error) => setError(e.message));
  }, [params, signIn, navigate]);
  return error ? <Alert>{error}</Alert> : <Spinner />;
}

function Routed() {
  const { me, loading } = useAuth();
  if (loading) return <Spinner />;
  if (!me) return <Login />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="bills" element={<Bills />} />
        <Route path="bills/:id" element={<BillDetail />} />
        <Route path="watchlists" element={<Watchlists />} />
        <Route path="watchlists/:id" element={<WatchlistDetail />} />
        <Route path="activity" element={<Activity limit={100} />} />
        <Route path="team" element={<Team />} />
        <Route path="settings" element={<Settings />} />
        <Route path="accept-invite" element={<AcceptInvite />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return <AuthProvider><BrowserRouter><Routed /></BrowserRouter></AuthProvider>;
}
