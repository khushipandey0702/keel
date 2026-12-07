"use client";

import { useState } from "react";

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

type Health = { status: string; service: string };
type Echo = { message: string; ok: boolean };
type Chat = { text: string; provider?: string | null; model?: string | null };

async function readError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: string };
    return body.detail ?? response.statusText;
  } catch {
    return response.statusText;
  }
}

export default function Home() {
  const [health, setHealth] = useState<string>("The API has not been checked yet.");
  const [echoInput, setEchoInput] = useState("Hello from Keel");
  const [echoOutput, setEchoOutput] = useState("");
  const [chatInput, setChatInput] = useState("What does a data profiler look at first?");
  const [chatOutput, setChatOutput] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  async function checkHealth() {
    setBusy("health");
    setHealth("Calling the API…");
    try {
      const response = await fetch(`${apiUrl}/health`);
      if (!response.ok) throw new Error(await readError(response));
      const body = (await response.json()) as Health;
      setHealth(`${body.service} is ${body.status}.`);
    } catch (error) {
      setHealth(
        error instanceof Error
          ? error.message
          : "The API did not answer. Start it on port 8000.",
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
      });
      if (!response.ok) throw new Error(await readError(response));
      const body = (await response.json()) as Echo;
      setEchoOutput(body.message);
    } catch (error) {
      setEchoOutput(error instanceof Error ? error.message : "Echo failed.");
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
      });
      if (!response.ok) throw new Error(await readError(response));
      const body = (await response.json()) as Chat;
      const via = body.provider ? ` (${body.provider})` : "";
      setChatOutput(`${body.text}${via}`);
    } catch (error) {
      setChatOutput(error instanceof Error ? error.message : "Chat failed.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-8 px-6 py-16">
      <header className="flex flex-col gap-3">
        <p className="text-sm font-medium tracking-wide text-zinc-500">Week 1</p>
        <h1 className="text-4xl font-semibold tracking-tight">Keel</h1>
        <p className="max-w-xl text-lg leading-8 text-zinc-600 dark:text-zinc-400">
          The browser is talking to FastAPI at{" "}
          <code className="rounded bg-black/[.06] px-1.5 py-0.5 font-mono text-[0.85em] dark:bg-white/[.08]">
            {apiUrl}
          </code>
          . Check the health route, echo a message, then try a model call.
        </p>
      </header>

      <section className="rounded-2xl border border-black/10 p-5 dark:border-white/10">
        <h2 className="text-lg font-medium">API health</h2>
        <p className="mt-2 min-h-6 text-zinc-700 dark:text-zinc-300">{health}</p>
        <button
          className="mt-4 h-10 rounded-full bg-foreground px-4 text-sm font-medium text-background disabled:opacity-50"
          onClick={checkHealth}
          disabled={busy !== null}
        >
          {busy === "health" ? "Checking…" : "Check API"}
        </button>
      </section>

      <section className="rounded-2xl border border-black/10 p-5 dark:border-white/10">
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

      <section className="rounded-2xl border border-black/10 p-5 dark:border-white/10">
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
