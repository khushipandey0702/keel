"use client";

import { useEffect, useState, type ChangeEvent } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { getSupabaseClient, supabaseConfigured } from "./lib/supabase";

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const maxUploadBytes = 8 * 1024 * 1024;
const requestTimeoutMs = 120_000;

type Health = { status: string; service: string };
type Echo = { message: string; ok: boolean };
type Chat = { text: string; provider?: string | null; model?: string | null };
type ProfileColumn = { name: string; dtype: string; null_pct: number; unique: number };
type PreviewRow = Record<string, string>;
type ProfileResult = {
  profile: {
    rows_profiled: number;
    duplicate_rows: number;
    columns: ProfileColumn[];
  };
  plan: {
    observation: string;
    decisions: { column: string; action: string; why: string; risk: string }[];
    code: string;
    risks: string[];
    student_explanation: string;
  };
  applied: { column?: string; action: string }[];
  skipped: { column?: string; action?: string; reason: string }[];
  preview: { before: PreviewRow[]; after: PreviewRow[] };
  provider?: string | null;
};
type ResultTab = "Diagnosis" | "Code" | "Before/After";
type ChartSeries = { name: string; data: number[] | Record<string, string | number>[] };
type EdaChart = { chart_type: string; title: string; x: string[]; series: ChartSeries[]; note?: string };
type EdaResult = {
  charts: EdaChart[];
  insights: { kind: string; text: string }[];
  summary: { rows_profiled: number; numeric_columns: number; categorical_columns: number };
};
type ContractResult = {
  filename: string;
  contract: { version: number; rows_profiled: number; columns: Record<string, { dtype: string; max_null_pct: number }> };
  profile: { rows_profiled: number; columns: number; duplicate_rows: number };
};
type DriftResult = {
  filename: string;
  result: { passed: boolean; issues: { column: string; type: string; detail: string }[]; rows_profiled: number; columns_checked: number; observed_columns: string[] };
};

type SessionInfo = { accessToken: string; email: string | null; userId: string };
type SavedProject = { id: string; project_name: string; goal?: string | null; created_at?: string };

type ApiError = { message: string; code?: string; status: number };

async function readApiError(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as {
      error?: { message?: string; code?: string };
      detail?: string;
    };
    return {
      message: body.error?.message ?? body.detail ?? response.statusText,
      code: body.error?.code,
      status: response.status,
    };
  } catch {
    return { message: response.statusText, status: response.status };
  }
}

function formatApiError(error: ApiError): string {
  return error.code ? `${error.message} (${error.code})` : error.message;
}

function requestError(error: unknown, fallback: string): string {
  if (error instanceof Error && error.name === "TimeoutError") {
    return "The request timed out after 120 seconds. Please retry.";
  }
  if (error instanceof TypeError) return fallback;
  return error instanceof Error ? error.message : fallback;
}

function PreviewTable({ title, rows }: { title: string; rows: PreviewRow[] }) {
  const columns = rows[0] ? Object.keys(rows[0]) : [];

  return (
    <div className="min-w-0">
      <h3 className="mb-2 text-sm font-semibold text-zinc-800 dark:text-zinc-200">
        {title}
      </h3>
      {rows.length === 0 ? (
        <p className="text-sm text-zinc-500">No rows to preview.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-black/10 dark:border-white/10">
          <table className="w-full border-collapse text-left text-sm">
            <thead className="bg-black/[.03] dark:bg-white/[.04]">
              <tr>
                {columns.map((column) => (
                  <th className="whitespace-nowrap px-3 py-2 font-medium" key={column}>
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr className="border-t border-black/5 dark:border-white/10" key={rowIndex}>
                  {columns.map((column) => (
                    <td className="max-w-56 truncate px-3 py-2" key={column}>
                      {row[column] ?? ""}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function SimpleBarChart({ chart }: { chart: EdaChart }) {
  const values = (chart.series[0]?.data ?? []).map((v) => (typeof v === "number" ? v : Number(v ?? 0)));
  const data = chart.x.map((label, i) => ({ label, value: values[i] ?? 0 }));
  return (
    <div className="rounded-lg border border-black/10 p-4 dark:border-white/10">
      <h3 className="text-sm font-semibold text-zinc-800 dark:text-zinc-200">{chart.title}</h3>
      <div className="mt-3 h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 24 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="currentColor" opacity={0.12} />
            <XAxis dataKey="label" tick={{ fontSize: 11 }} interval={0} angle={-20} textAnchor="end" height={50} />
            <YAxis tick={{ fontSize: 11 }} allowDecimals={false} />
            <Tooltip cursor={{ fill: "rgba(0,0,0,0.04)" }} />
            <Bar dataKey="value" fill="#059669" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      {chart.note ? <p className="mt-3 text-xs text-zinc-500">{chart.note}</p> : null}
    </div>
  );
}

function CorrelationHeatmap({ chart }: { chart: EdaChart }) {
  const rows = (chart.series[0]?.data ?? []) as Record<string, string | number>[];
  const cols = chart.x;
  const cells = rows.flatMap((row) =>
    cols.map((col) => ({
      row: String(row.column ?? ""),
      col,
      value: Number(row[col] ?? 0),
    })),
  );
  const colorFor = (v: number) => {
    const clamped = Math.max(-1, Math.min(1, v));
    const alpha = 0.08 + Math.abs(clamped) * 0.55;
    return clamped >= 0 ? `rgba(5,150,105,${alpha})` : `rgba(244,63,94,${alpha})`;
  };
  return (
    <div className="rounded-lg border border-black/10 p-4 dark:border-white/10">
      <h3 className="text-sm font-semibold text-zinc-800 dark:text-zinc-200">{chart.title}</h3>
      <div className="mt-3 grid gap-1" style={{ gridTemplateColumns: `120px repeat(${cols.length}, minmax(56px, 1fr))` }}>
        <div />
        {cols.map((c) => <div key={`h-${c}`} className="truncate px-1 text-center text-[11px] font-medium text-zinc-600 dark:text-zinc-400" title={c}>{c}</div>)}
        {rows.map((row, i) => (
          <div key={`row-${i}`} className="contents">
            <div className="truncate px-1 py-2 text-[11px] font-medium text-zinc-700 dark:text-zinc-300" title={String(row.column ?? "")}>{String(row.column ?? "")}</div>
            {cols.map((c) => {
              const v = Number(row[c] ?? 0);
              return (
                <div key={`${i}-${c}`} className="rounded px-1 py-2 text-center text-[11px] tabular-nums text-zinc-800 dark:text-zinc-100" style={{ backgroundColor: colorFor(v) }} title={`${String(row.column ?? "")} vs ${c}: ${v.toFixed(2)}`}>
                  {v.toFixed(2)}
                </div>
              );
            })}
          </div>
        ))}
      </div>
      <div className="mt-3 h-10">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={cells.map((c) => ({ name: `${c.row}/${c.col}`, value: c.value }))} margin={{ top: 0, right: 0, left: 0, bottom: 0 }}>
            <XAxis dataKey="name" hide />
            <YAxis hide domain={[-1, 1]} />
            <Tooltip formatter={(value) => (typeof value === "number" ? value.toFixed(3) : String(value ?? ""))} />
            <Bar dataKey="value" radius={[2, 2, 0, 0]}>
              {cells.map((c, idx) => <Cell key={idx} fill={c.value >= 0 ? "#059669" : "#f43f5e"} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      {chart.note ? <p className="mt-2 text-xs text-zinc-500">{chart.note}</p> : null}
    </div>
  );
}

export default function Home() {
  const [health, setHealth] = useState<string>("The API has not been checked yet.");
  const [healthReady, setHealthReady] = useState(false);
  const [echoInput, setEchoInput] = useState("Hello from Keel");
  const [echoOutput, setEchoOutput] = useState("");
  const [chatInput, setChatInput] = useState("What does a data profiler look at first?");
  const [chatOutput, setChatOutput] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [profileError, setProfileError] = useState("");
  const [profileResult, setProfileResult] = useState<ProfileResult | null>(null);
  const [resultTab, setResultTab] = useState<ResultTab>("Diagnosis");
  const [busy, setBusy] = useState<string | null>(null);
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authMessage, setAuthMessage] = useState("");
  const signedIn = Boolean(session?.accessToken);
  const canUseProtected = healthReady && signedIn;
  const [savedProjects, setSavedProjects] = useState<SavedProject[]>([]);
  const [edaFile, setEdaFile] = useState<File | null>(null);
  const [edaError, setEdaError] = useState("");
  const [edaResult, setEdaResult] = useState<EdaResult | null>(null);
  const [contractFile, setContractFile] = useState<File | null>(null);
  const [contractError, setContractError] = useState("");
  const [contractNotice, setContractNotice] = useState("");
  const [contractResult, setContractResult] = useState<ContractResult | null>(null);
  const [contractJson, setContractJson] = useState("");
  const [driftFile, setDriftFile] = useState<File | null>(null);
  const [driftError, setDriftError] = useState("");
  const [driftResult, setDriftResult] = useState<DriftResult | null>(null);

  async function exportCaseStudy() {
    if (!profileResult) return;
    setBusy("export");
    try {
      const response = await fetch(`${apiUrl}/api/export`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_name: selectedFile?.name?.replace(/\.csv$/i, "") || "Keel Project",
          goal: "Profile, clean, and explain a messy CSV dataset.",
          profile: profileResult.profile,
          plan: profileResult.plan,
          drift: driftResult?.result ?? null,
        }),
        signal: AbortSignal.timeout(requestTimeoutMs),
      });
      if (!response.ok) throw await readApiError(response);
      const body = (await response.json()) as { markdown: string };
      const blob = new Blob([body.markdown], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${(selectedFile?.name ?? "keel-case-study").replace(/\.csv$/i, "")}.case-study.md`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      setProfileError(requestError(error, "Could not export the case study."));
    } finally {
      setBusy(null);
    }
  }

  function authHeaders(): HeadersInit {
    return session?.accessToken ? { Authorization: `Bearer ${session.accessToken}` } : {};
  }

  function handleApiAuthError(error: unknown): boolean {
    const api = error as ApiError | undefined;
    if (api && (api.status === 401 || api.code === "AUTH_INVALID" || api.code === "AUTH_MISSING")) {
      setSession(null);
      setSavedProjects([]);
      setAuthMessage("Your session expired. Please sign in again.");
      void getSupabaseClient()?.auth.signOut();
      return true;
    }
    return false;
  }

  function friendlyApiMessage(error: unknown, fallback: string): string {
    const api = error as ApiError | undefined;
    if (api && (api.status === 429 || api.code === "QUOTA_EXCEEDED")) {
      return "Daily limit reached. Try again tomorrow.";
    }
    if (api && typeof api.message === "string" && typeof api.status === "number") {
      return formatApiError(api);
    }
    return requestError(error, fallback);
  }

  async function loadProjects(token?: string) {
    const accessToken = token ?? session?.accessToken;
    if (!accessToken) { setSavedProjects([]); return; }
    try {
      const response = await fetch(`${apiUrl}/api/projects`, {
        headers: { Authorization: `Bearer ${accessToken}` },
        signal: AbortSignal.timeout(requestTimeoutMs),
      });
      if (!response.ok) return;
      const body = (await response.json()) as { projects?: SavedProject[] };
      setSavedProjects(Array.isArray(body.projects) ? body.projects : []);
    } catch {
      // ignore project load errors in UI
    }
  }

  useEffect(() => {
    const client = getSupabaseClient();
    if (!client) return;
    void client.auth.getSession().then(({ data }) => {
      const s = data.session;
      if (s?.access_token && s.user) {
        setSession({ accessToken: s.access_token, email: s.user.email ?? null, userId: s.user.id });
        void loadProjects(s.access_token);
      }
    });
    const { data: sub } = client.auth.onAuthStateChange((_event, next) => {
      if (next?.access_token && next.user) {
        const info = { accessToken: next.access_token, email: next.user.email ?? null, userId: next.user.id };
        setSession(info);
        void loadProjects(next.access_token);
      } else {
        setSession(null);
        setSavedProjects([]);
      }
    });
    return () => { sub.subscription.unsubscribe(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function signIn() {
    const client = getSupabaseClient();
    if (!client) { setAuthMessage("Supabase auth is not configured in the web app (set NEXT_PUBLIC_SUPABASE_URL/ANON_KEY)."); return; }
    setBusy("auth"); setAuthMessage("");
    try {
      const { error } = await client.auth.signInWithPassword({ email: authEmail.trim(), password: authPassword });
      if (error) throw error;
      setAuthMessage("Signed in.");
      setAuthPassword("");
    } catch (error) {
      setAuthMessage(error instanceof Error ? error.message : "Could not sign in.");
    } finally { setBusy(null); }
  }

  async function signUp() {
    const client = getSupabaseClient();
    if (!client) { setAuthMessage("Supabase auth is not configured in the web app (set NEXT_PUBLIC_SUPABASE_URL/ANON_KEY)."); return; }
    setBusy("auth"); setAuthMessage("");
    try {
      const { error } = await client.auth.signUp({ email: authEmail.trim(), password: authPassword });
      if (error) throw error;
      setAuthMessage("Account created. If email confirmation is enabled, confirm then sign in.");
    } catch (error) {
      setAuthMessage(error instanceof Error ? error.message : "Could not sign up.");
    } finally { setBusy(null); }
  }

  async function signOut() {
    const client = getSupabaseClient();
    if (!client) return;
    setBusy("auth"); setAuthMessage("");
    try {
      await client.auth.signOut();
      setSession(null);
      setSavedProjects([]);
      setAuthMessage("Signed out.");
    } finally { setBusy(null); }
  }

  async function checkHealth() {
    setBusy("health");
    setHealthReady(false);
    setHealth("Calling the API...");
    try {
      const response = await fetch(`${apiUrl}/health`, {
        signal: AbortSignal.timeout(requestTimeoutMs),
      });
      if (!response.ok) throw await readApiError(response);
      const body = (await response.json()) as Health & { auth_configured?: boolean; db_configured?: boolean };
      const extras = [
        body.auth_configured ? "auth configured" : "auth local mode",
        body.db_configured ? "db configured" : "db not configured",
      ].join(", ");
      setHealth(`${body.service} is ${body.status} (${extras}).`);
      setHealthReady(true);
    } catch (error) {
      setHealth(
        friendlyApiMessage(
          error,
          "Can't reach the API. Start FastAPI on port 8000 and check again.",
        ),
      );
    } finally {
      setBusy(null);
    }
  }

  function chooseFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    setProfileResult(null);
    setProfileError("");

    if (!file) {
      setSelectedFile(null);
      return;
    }
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setSelectedFile(null);
      setProfileError("Choose a file with the .csv extension.");
      event.target.value = "";
      return;
    }
    if (file.size > maxUploadBytes) {
      setSelectedFile(null);
      setProfileError("This file is larger than 8 MB. Choose a smaller CSV.");
      event.target.value = "";
      return;
    }

    setSelectedFile(file);
  }

  async function profileFile() {
    if (!selectedFile || !healthReady) return;

    setBusy("profile");
    setProfileError("");
    setProfileResult(null);
    try {
      const formData = new FormData();
      formData.append("file", selectedFile);
      const response = await fetch(`${apiUrl}/api/profile`, {
        method: "POST",
        headers: authHeaders(),
        body: formData,
        signal: AbortSignal.timeout(requestTimeoutMs),
      });
      if (!response.ok) throw await readApiError(response);
      const body = (await response.json()) as ProfileResult & { project?: { id: string } | null };
      setProfileResult(body);
      setResultTab("Diagnosis");
      if (session?.accessToken) void loadProjects(session.accessToken);
    } catch (error) {
      setProfileError(
        friendlyApiMessage(
          error,
          "Can't reach the API. Check FastAPI is running, then try again.",
        ),
      );
    } finally {
      setBusy(null);
    }
  }

  async function sendEcho() {
    setBusy("echo");
    setEchoOutput("");
    try {
      const response = await fetch(`${apiUrl}/api/echo`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: echoInput }),
        signal: AbortSignal.timeout(requestTimeoutMs),
      });
      if (!response.ok) throw await readApiError(response);
      const body = (await response.json()) as Echo;
      setEchoOutput(body.message);
    } catch (error) {
      setEchoOutput(friendlyApiMessage(error, "Can't reach the API. Check FastAPI and retry."));
    } finally {
      setBusy(null);
    }
  }

  async function sendChat() {
    setBusy("chat");
    setChatOutput("");
    try {
      const response = await fetch(`${apiUrl}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify({ message: chatInput }),
        signal: AbortSignal.timeout(requestTimeoutMs),
      });
      if (!response.ok) throw await readApiError(response);
      const body = (await response.json()) as Chat;
      const via = body.provider ? ` (${body.provider})` : "";
      setChatOutput(`${body.text}${via}`);
    } catch (error) {
      if (handleApiAuthError(error)) setChatOutput("Your session expired. Please sign in again.");
      else setChatOutput(friendlyApiMessage(error, "Can't reach the API. Check FastAPI and retry."));
    } finally {
      setBusy(null);
    }
  }

  function pickCsv(file: File | null, setFile: (f: File | null) => void, setError: (m: string) => void, clear: () => void) {
    clear();
    if (!file) { setFile(null); return; }
    if (!file.name.toLowerCase().endsWith(".csv")) { setFile(null); setError("Choose a file with the .csv extension."); return; }
    if (file.size > maxUploadBytes) { setFile(null); setError("This file is larger than 8 MB. Choose a smaller CSV."); return; }
    setFile(file);
  }

  async function runEda() {
    if (!edaFile || !healthReady) return;
    setBusy("eda"); setEdaError(""); setEdaResult(null);
    try {
      const formData = new FormData(); formData.append("file", edaFile);
      const response = await fetch(`${apiUrl}/api/eda`, { method: "POST", headers: authHeaders(), body: formData, signal: AbortSignal.timeout(requestTimeoutMs) });
      if (!response.ok) throw await readApiError(response);
      setEdaResult((await response.json()) as EdaResult);
    } catch (error) {
      if (handleApiAuthError(error)) setEdaError("Your session expired. Please sign in again.");
      else setEdaError(friendlyApiMessage(error, "Can't reach the API. Check FastAPI and retry."));
    } finally { setBusy(null); }
  }

  async function createContract() {
    if (!contractFile || !healthReady) return;
    setBusy("contract"); setContractError(""); setContractNotice(""); setContractResult(null);
    try {
      const formData = new FormData(); formData.append("file", contractFile);
      const response = await fetch(`${apiUrl}/api/contract`, { method: "POST", headers: authHeaders(), body: formData, signal: AbortSignal.timeout(requestTimeoutMs) });
      if (!response.ok) throw await readApiError(response);
      const body = (await response.json()) as ContractResult;
      setContractResult(body);
      setContractJson(JSON.stringify(body.contract, null, 2));
    } catch (error) {
      if (handleApiAuthError(error)) setContractError("Your session expired. Please sign in again.");
      else setContractError(friendlyApiMessage(error, "Can't reach the API. Check FastAPI and retry."));
    } finally { setBusy(null); }
  }

  async function runDriftCheck() {
    if (!driftFile || !healthReady || !contractJson.trim()) return;
    setBusy("drift"); setDriftError(""); setContractNotice(""); setDriftResult(null);
    try {
      const formData = new FormData();
      formData.append("file", driftFile);
      formData.append("contract", contractJson);
      const response = await fetch(`${apiUrl}/api/contract/check`, { method: "POST", headers: authHeaders(), body: formData, signal: AbortSignal.timeout(requestTimeoutMs) });
      if (!response.ok) throw await readApiError(response);
      setDriftResult((await response.json()) as DriftResult);
    } catch (error) {
      if (handleApiAuthError(error)) setDriftError("Your session expired. Please sign in again.");
      else setDriftError(friendlyApiMessage(error, "Can't reach the API. Check FastAPI and retry."));
    } finally { setBusy(null); }
  }

  return (
    <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-8 px-6 py-12">
      <header className="flex flex-col gap-3">
        <p className="text-sm font-medium tracking-wide text-zinc-500">DATA WORKBENCH</p>
        <h1 className="text-4xl font-semibold tracking-tight">Keel</h1>
        <p className="max-w-xl text-lg leading-8 text-zinc-600 dark:text-zinc-400">
          Messy data in. A pipeline you can explain out. FastAPI is at{" "}
          <code className="rounded bg-black/[.06] px-1.5 py-0.5 font-mono text-[0.85em] dark:bg-white/[.08]">
            {apiUrl}
          </code>
          . Check the API, then profile a CSV.
        </p>
      </header>

      <section className="border-y border-black/10 py-5 dark:border-white/10">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-lg font-medium">API health</h2>
            <p aria-live="polite" className="mt-1 min-h-6 text-sm text-zinc-600 dark:text-zinc-400">
              {health}
            </p>
          </div>
          <button
            className="h-10 rounded-lg bg-foreground px-4 text-sm font-medium text-background disabled:opacity-50"
            onClick={checkHealth}
            disabled={busy !== null}
          >
            {busy === "health" ? "Checking…" : "Check API"}
          </button>
        </div>

      <section className="grid gap-4 border-b border-black/10 pb-6 dark:border-white/10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="space-y-3">
          <h2 className="text-lg font-medium">Account (optional, for saved history/quota)</h2>
          <p className="text-sm text-zinc-600 dark:text-zinc-400">
            {supabaseConfigured
              ? (session ? `Signed in as ${session.email ?? session.userId}.` : "Sign in to save projects and enforce per-user quota when the API is configured.")
              : "Supabase web auth is not configured. Local mode still works; configure NEXT_PUBLIC_SUPABASE_URL/ANON_KEY to enable sign-in."}
          </p>
          {session ? (
            <div className="flex flex-wrap gap-2">
              <button className="h-10 rounded-lg border border-black/10 px-4 text-sm font-medium disabled:opacity-50 dark:border-white/15" onClick={signOut} disabled={busy !== null}>{busy === "auth" ? "Working..." : "Sign out"}</button>
              <button className="h-10 rounded-lg border border-black/10 px-4 text-sm font-medium disabled:opacity-50 dark:border-white/15" onClick={() => void loadProjects()} disabled={busy !== null}>Refresh saved projects</button>
            </div>
          ) : (
            <div className="space-y-2">
              <input className="w-full rounded-xl border border-black/10 bg-transparent px-3 py-2 outline-none dark:border-white/15" placeholder="Email" value={authEmail} onChange={(e) => setAuthEmail(e.target.value)} />
              <input className="w-full rounded-xl border border-black/10 bg-transparent px-3 py-2 outline-none dark:border-white/15" placeholder="Password" type="password" value={authPassword} onChange={(e) => setAuthPassword(e.target.value)} />
              <div className="flex flex-wrap gap-2">
                <button className="h-10 rounded-lg bg-foreground px-4 text-sm font-medium text-background disabled:opacity-50" onClick={signIn} disabled={busy !== null || !supabaseConfigured || !authEmail.trim() || !authPassword}>{busy === "auth" ? "Working..." : "Sign in"}</button>
                <button className="h-10 rounded-lg border border-black/10 px-4 text-sm font-medium disabled:opacity-50 dark:border-white/15" onClick={signUp} disabled={busy !== null || !supabaseConfigured || !authEmail.trim() || !authPassword}>Sign up</button>
              </div>
            </div>
          )}
          {authMessage ? <p className="text-sm text-zinc-600 dark:text-zinc-400">{authMessage}</p> : null}
        </div>
        <div>
          <h3 className="text-sm font-semibold">Saved projects</h3>
          {session ? (
            savedProjects.length > 0 ? (
              <ul className="mt-2 space-y-2 text-sm">
                {savedProjects.map((p) => (
                  <li key={p.id} className="rounded-lg border border-black/10 px-3 py-2 dark:border-white/10">
                    <div className="font-medium">{p.project_name}</div>
                    <div className="text-xs text-zinc-500">{p.created_at ? new Date(p.created_at).toLocaleString() : "Saved"}</div>
                  </li>
                ))}
              </ul>
            ) : <p className="mt-2 text-sm text-zinc-500">No saved projects yet. Profile a CSV while signed in.</p>
          ) : <p className="mt-2 text-sm text-zinc-500">Sign in to load saved project history.</p>}
        </div>
      </section>
      </section>

      <section className="grid gap-6 border-b border-black/10 pb-8 dark:border-white/10 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
        <div>
          <h2 className="text-xl font-semibold">Smart data profiler</h2>
          <p className="mt-2 max-w-md text-sm leading-6 text-zinc-600 dark:text-zinc-400">
            Profile missing values, duplicates, and numeric ranges. Keel previews only the first 10 rows before and after the proposed cleaning.
          </p>
          <p className="mt-3 text-xs text-zinc-500">CSV only · 8 MB maximum · up to 5,000 rows</p>
        </div>

        <div className="min-w-0">
          <label className="flex min-h-36 cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-black/20 bg-black/[.02] px-5 py-6 text-center hover:bg-black/[.04] dark:border-white/20 dark:bg-white/[.02] dark:hover:bg-white/[.05]">
            <span className="text-sm font-medium">
              {selectedFile ? selectedFile.name : "Choose a CSV file"}
            </span>
            <span className="mt-1 text-xs text-zinc-500">
              {selectedFile
                ? `${(selectedFile.size / 1024).toFixed(1)} KB`
                : "Select a .csv file up to 8 MB"}
            </span>
            <input
              accept=".csv,text/csv"
              className="sr-only"
              onChange={chooseFile}
              type="file"
            />
          </label>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <button
              className="h-10 rounded-lg bg-foreground px-4 text-sm font-medium text-background disabled:cursor-not-allowed disabled:opacity-45"
              disabled={busy !== null || !healthReady || selectedFile === null}
              onClick={profileFile}
            >
              {busy === "profile" ? "Profiling…" : "Profile CSV"}
            </button>
            {!healthReady ? (
              <span className="text-xs text-zinc-500">
                {health.startsWith("Can't reach")
                  ? "API unavailable; start FastAPI to enable profiling."
                  : "Check API health to enable profiling."}
              </span>
            ) : !signedIn ? (
              <span className="text-xs text-zinc-500">Sign in to use Keel.</span>
            ) : null}
          </div>
          {profileError ? (
            <p aria-live="assertive" className="mt-3 text-sm text-red-700 dark:text-red-300">
              {profileError}
            </p>
          ) : null}
        </div>
      </section>

      {profileResult ? (
        <section aria-label="Profile results" className="min-w-0">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-xl font-semibold">Profile results</h2>
              <p className="mt-1 text-sm text-zinc-500">
                {profileResult.profile.rows_profiled} rows profiled · {profileResult.profile.columns.length} columns · {profileResult.profile.duplicate_rows} duplicate rows
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button type="button" className="rounded-lg border border-black/10 px-3 py-1.5 text-xs font-medium disabled:opacity-50 dark:border-white/15" disabled={busy !== null} onClick={exportCaseStudy}>{busy === "export" ? "Exporting..." : "Export case study"}</button>
              <span className="rounded-full border border-emerald-700/20 bg-emerald-700/5 px-2.5 py-1 text-xs font-medium text-emerald-800 dark:text-emerald-300">
                via {profileResult.provider ?? "freelm"}
              </span>
            </div>
          </div>

          <div aria-label="Profile result views" className="mt-5 flex gap-1 border-b border-black/10 dark:border-white/10" role="tablist">
            {(["Diagnosis", "Code", "Before/After"] as const).map((tab) => (
              <button
                aria-selected={resultTab === tab}
                className={`border-b-2 px-3 py-2.5 text-sm ${resultTab === tab ? "border-emerald-700 font-medium text-emerald-800 dark:text-emerald-300" : "border-transparent text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200"}`}
                key={tab}
                onClick={() => setResultTab(tab)}
                role="tab"
                type="button"
              >
                {tab}
              </button>
            ))}
          </div>

          <div className="pt-5" role="tabpanel">
            {resultTab === "Diagnosis" ? (
              <div className="max-w-3xl space-y-4">
                <p className="leading-7 text-zinc-800 dark:text-zinc-200">{profileResult.plan.observation}</p>
                <p className="text-sm leading-6 text-zinc-600 dark:text-zinc-400">{profileResult.plan.student_explanation}</p>
                <div>
                  <h3 className="text-sm font-semibold">Risks to review</h3>
                  <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-zinc-600 dark:text-zinc-400">
                    {profileResult.plan.risks.map((risk, index) => <li key={`${risk}-${index}`}>{risk}</li>)}
                  </ul>
                </div>
                <p className="text-xs text-zinc-500">
                  {profileResult.applied.length} cleaning actions applied · {profileResult.skipped.length} skipped
                </p>
                {profileResult.skipped.length > 0 ? (
                  <ul className="list-disc pl-5 text-xs text-amber-800 dark:text-amber-300">
                    {profileResult.skipped.map((item, index) => (
                      <li key={`${item.action ?? "action"}-${index}`}>
                        {item.action ?? "Action"}{item.column ? ` on ${item.column}` : ""}: {item.reason}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}
            {resultTab === "Code" ? (
              <pre className="max-h-[32rem] overflow-auto rounded-lg bg-zinc-950 p-4 text-sm leading-6 text-zinc-100">
                <code>{profileResult.plan.code}</code>
              </pre>
            ) : null}
            {resultTab === "Before/After" ? (
              <div className="grid min-w-0 gap-6 xl:grid-cols-2">
                <PreviewTable title="Before · first 10 rows" rows={profileResult.preview.before} />
                <PreviewTable title="After · first 10 rows" rows={profileResult.preview.after} />
              </div>
            ) : null}
          </div>
        </section>
      ) : null}

      <section className="grid gap-6 border-t border-black/10 pt-6 dark:border-white/10 lg:grid-cols-2">
        <div className="space-y-3">
          <h2 className="text-xl font-semibold">Auto-EDA</h2>
          <p className="text-sm text-zinc-600 dark:text-zinc-400">Quick charts computed by Python (no raw data sent to a model). Uses the first 5,000 rows.</p>
          {!signedIn ? <p className="text-xs text-zinc-500">Sign in to use Keel.</p> : null}
          <input accept=".csv,text/csv" type="file" className="block w-full text-sm" onChange={(e) => pickCsv(e.target.files?.[0] ?? null, setEdaFile, setEdaError, () => setEdaResult(null))} />
          <button className="h-10 rounded-lg border border-black/10 px-4 text-sm font-medium disabled:opacity-50 dark:border-white/15" disabled={busy !== null || !canUseProtected || !edaFile} onClick={runEda} title={!signedIn ? "Sign in to use Keel" : undefined}>{busy === "eda" ? "Analyzing..." : "Run EDA"}</button>
          {edaError ? <p aria-live="assertive" className="text-sm text-red-700 dark:text-red-300">{edaError}</p> : null}
        </div>
        <div className="space-y-3">
          {edaResult ? (
            <>
              <p className="text-sm text-zinc-500">{edaResult.summary.rows_profiled} rows ? {edaResult.summary.numeric_columns} numeric ? {edaResult.summary.categorical_columns} categorical columns</p>
              <div className="space-y-4">
                {edaResult.charts.map((chart, i) => chart.chart_type === "heatmap" ? <CorrelationHeatmap key={i} chart={chart} /> : <SimpleBarChart key={i} chart={chart} />)}
              </div>
              <ul className="list-disc space-y-1 pl-5 text-sm text-zinc-600 dark:text-zinc-400">
                {edaResult.insights.map((ins, i) => <li key={i}><span className="font-medium">{ins.kind}:</span> {ins.text}</li>)}
              </ul>
            </>
          ) : <p className="text-sm text-zinc-500">EDA results will appear here.</p>}
        </div>
      </section>

      <section className="grid gap-6 border-t border-black/10 pt-6 dark:border-white/10 lg:grid-cols-2">
        <div className="space-y-3">
          <h2 className="text-xl font-semibold">Schema contract & drift</h2>
          <p className="text-sm text-zinc-600 dark:text-zinc-400">Build a contract from a trusted CSV, then check a new file for missing columns, dtype changes, or null% drift.</p>
          {!signedIn ? <p className="text-xs text-zinc-500">Sign in to use Keel.</p> : null}
          <label className="block text-sm font-medium">1. Build contract from CSV</label>
          <input accept=".csv,text/csv" type="file" className="block w-full text-sm" onChange={(e) => pickCsv(e.target.files?.[0] ?? null, setContractFile, setContractError, () => setContractResult(null))} />
          <button className="h-10 rounded-lg border border-black/10 px-4 text-sm font-medium disabled:opacity-50 dark:border-white/15" disabled={busy !== null || !canUseProtected || !contractFile} onClick={createContract} title={!signedIn ? "Sign in to use Keel" : undefined}>{busy === "contract" ? "Building..." : "Build contract"}</button>
          {contractError ? <p aria-live="assertive" className="text-sm text-red-700 dark:text-red-300">{contractError}</p> : null}
          {contractNotice ? <p aria-live="polite" className="text-xs text-emerald-700 dark:text-emerald-300">{contractNotice}</p> : null}
          {contractResult ? <p className="text-xs text-zinc-500">Contract ready for {contractResult.filename} ({contractResult.profile.columns} columns). JSON loaded below.</p> : null}
          <div className="flex flex-wrap items-center gap-2">
            <label className="block text-sm font-medium">Contract JSON</label>
            <button type="button" className="rounded border border-black/10 px-2 py-1 text-xs disabled:opacity-50 dark:border-white/15" disabled={!contractJson.trim()} onClick={async () => { try { await navigator.clipboard.writeText(contractJson); setContractNotice("Contract JSON copied."); setContractError(""); } catch { setContractError("Could not copy contract JSON."); } }}>Copy JSON</button>
            <button type="button" className="rounded border border-black/10 px-2 py-1 text-xs disabled:opacity-50 dark:border-white/15" disabled={!contractJson.trim()} onClick={() => { const blob = new Blob([contractJson], { type: "application/json" }); const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = url; const base = (contractResult?.filename ?? "contract").toLowerCase().endsWith('.csv') ? (contractResult?.filename ?? 'contract').slice(0,-4) : (contractResult?.filename ?? 'contract'); a.download = `${base}.contract.json`; a.click(); URL.revokeObjectURL(url); }}>Download JSON</button>
            <button type="button" className="rounded border border-black/10 px-2 py-1 text-xs disabled:opacity-50 dark:border-white/15" disabled={!contractJson.trim() && !contractResult && !driftResult} onClick={() => { setContractJson(""); setContractResult(null); setDriftResult(null); setDriftError(""); setContractError(""); }}>Clear</button>
          </div>
          <textarea className="min-h-32 w-full rounded-xl border border-black/10 bg-transparent px-3 py-2 font-mono text-xs outline-none dark:border-white/15" value={contractJson} onChange={(e) => { setContractJson(e.target.value); setContractError(""); }} placeholder="Build a contract or paste contract JSON here" />
        </div>
        <div className="space-y-3">
          <label className="block text-sm font-medium">2. Check a new CSV against contract</label>
          <input accept=".csv,text/csv" type="file" className="block w-full text-sm" onChange={(e) => pickCsv(e.target.files?.[0] ?? null, setDriftFile, setDriftError, () => setDriftResult(null))} />
          <button className="h-10 rounded-lg bg-foreground px-4 text-sm font-medium text-background disabled:opacity-50" disabled={busy !== null || !canUseProtected || !driftFile || !contractJson.trim()} onClick={runDriftCheck} title={!signedIn ? "Sign in to use Keel" : undefined}>{busy === "drift" ? "Checking drift..." : "Check drift"}</button>
          {driftError ? <p aria-live="assertive" className="text-sm text-red-700 dark:text-red-300">{driftError}</p> : null}
          {driftResult ? (
            <div className={`rounded-lg border p-4 ${driftResult.result.passed ? "border-emerald-700/30 bg-emerald-700/5" : "border-amber-700/30 bg-amber-700/5"}`}>
              <p className="text-sm font-semibold">{driftResult.result.passed ? "Pass: no drift issues found" : `Fail: ${driftResult.result.issues.length} issue(s) found`}</p>
              <p className="mt-1 text-xs text-zinc-500">{driftResult.filename} ? {driftResult.result.rows_profiled} rows checked</p>
              {driftResult.result.issues.length > 0 ? (
                <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-zinc-700 dark:text-zinc-300">
                  {driftResult.result.issues.map((issue, i) => <li key={i}><span className="font-medium">{issue.column}</span> [{issue.type}]: {issue.detail}</li>)}
                </ul>
              ) : null}
            </div>
          ) : <p className="text-sm text-zinc-500">Drift check result will appear here.</p>}
        </div>
      </section>

      <section className="border-t border-black/10 pt-6 dark:border-white/10">
        <h2 className="text-lg font-medium">Echo</h2>
        <input
          className="mt-3 w-full rounded-xl border border-black/10 bg-transparent px-3 py-2 outline-none dark:border-white/15"
          value={echoInput}
          onChange={(event) => setEchoInput(event.target.value)}
        />
        <button
          className="mt-4 h-10 rounded-full border border-black/10 px-4 text-sm font-medium disabled:opacity-50 dark:border-white/15"
          onClick={sendEcho}
          disabled={busy !== null || echoInput.trim().length === 0}
        >
          {busy === "echo" ? "Sending…" : "Send echo"}
        </button>
        {echoOutput ? (
          <p className="mt-3 text-zinc-700 dark:text-zinc-300">{echoOutput}</p>
        ) : null}
      </section>

      <section className="border-t border-black/10 pt-6 dark:border-white/10">
        <h2 className="text-lg font-medium">Ask Keel</h2>
        <p className="mt-2 text-sm leading-6 text-zinc-500">
          This calls <code>POST /api/chat</code>. Add <code>GEMINI_API_KEY</code> to{" "}
          <code>apps/api/.env</code> before you expect a model answer.
        </p>
        <textarea
          className="mt-3 min-h-24 w-full rounded-xl border border-black/10 bg-transparent px-3 py-2 outline-none dark:border-white/15"
          value={chatInput}
          onChange={(event) => setChatInput(event.target.value)}
        />
        <button
          className="mt-4 h-10 rounded-full border border-black/10 px-4 text-sm font-medium disabled:opacity-50 dark:border-white/15"
          onClick={sendChat}
          disabled={busy !== null || !canUseProtected || chatInput.trim().length === 0}
          title={!signedIn ? "Sign in to use Keel" : undefined}
        >
          {busy === "chat" ? "Asking…" : "Ask"}
        </button>
        {chatOutput ? (
          <p className="mt-3 whitespace-pre-wrap text-zinc-700 dark:text-zinc-300">
            {chatOutput}
          </p>
        ) : null}
      </section>
    </main>
  );
}
