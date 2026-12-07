"use client";

import { useState, type ChangeEvent } from "react";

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

async function readError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as {
      error?: { message?: string };
      detail?: string;
    };
    return body.error?.message ?? body.detail ?? response.statusText;
  } catch {
    return response.statusText;
  }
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

  async function checkHealth() {
    setBusy("health");
    setHealthReady(false);
    setHealth("Calling the API…");
    try {
      const response = await fetch(`${apiUrl}/health`, {
        signal: AbortSignal.timeout(requestTimeoutMs),
      });
      if (!response.ok) throw new Error(await readError(response));
      const body = (await response.json()) as Health;
      setHealth(`${body.service} is ${body.status}.`);
      setHealthReady(true);
    } catch (error) {
      setHealth(
        requestError(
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
        body: formData,
        signal: AbortSignal.timeout(requestTimeoutMs),
      });
      if (!response.ok) throw new Error(await readError(response));
      setProfileResult((await response.json()) as ProfileResult);
      setResultTab("Diagnosis");
    } catch (error) {
      setProfileError(
        requestError(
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
      if (!response.ok) throw new Error(await readError(response));
      const body = (await response.json()) as Echo;
      setEchoOutput(body.message);
    } catch (error) {
      setEchoOutput(requestError(error, "Can't reach the API. Check FastAPI and retry."));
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
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: chatInput }),
        signal: AbortSignal.timeout(requestTimeoutMs),
      });
      if (!response.ok) throw new Error(await readError(response));
      const body = (await response.json()) as Chat;
      const via = body.provider ? ` (${body.provider})` : "";
      setChatOutput(`${body.text}${via}`);
    } catch (error) {
      setChatOutput(requestError(error, "Can't reach the API. Check FastAPI and retry."));
    } finally {
      setBusy(null);
    }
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
            <span className="rounded-full border border-emerald-700/20 bg-emerald-700/5 px-2.5 py-1 text-xs font-medium text-emerald-800 dark:text-emerald-300">
              via {profileResult.provider ?? "freelm"}
            </span>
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
          disabled={busy !== null || chatInput.trim().length === 0}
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
