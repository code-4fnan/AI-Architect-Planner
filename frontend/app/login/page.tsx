"use client";
import { useState } from "react";
import { api, setToken } from "@/lib/api";
import { ErrorNote, Logo } from "@/components/ui";

export default function Login() {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const next = () => {
    const n = new URLSearchParams(location.search).get("next");
    location.href = n && n.startsWith("/") ? n : "/projects";
  };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await api(`/auth/${mode}`, { method: "POST", auth: false, json: mode === "login" ? { email, password } : { email, password, name } });
      setToken(r.token);
      next();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  };
  const guest = async () => {
    setBusy(true);
    try {
      const r = await api("/auth/guest", { method: "POST", auth: false });
      setToken(r.token);
      next();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <div className="flex min-h-[calc(100vh-57px)] items-center justify-center px-5 py-12">
      <div className="w-full max-w-sm space-y-6">
        <div className="text-center">
          <Logo className="mx-auto h-12 w-12" />
          <h1 className="mt-4 text-4xl">{mode === "login" ? "Welcome back" : "Create your account"}</h1>
          <p className="mt-2 text-sm text-white/50">{mode === "login" ? "Your saved homes are waiting." : "Keep your homes and come back to them anytime."}</p>
        </div>
        <form className="card space-y-4 p-6" onSubmit={submit}>
          {mode === "register" && (
            <div><label className="label" htmlFor="name">Name</label><input id="name" className="input" value={name} onChange={(e) => setName(e.target.value)} /></div>
          )}
          <div><label className="label" htmlFor="email">Email</label><input id="email" type="email" required className="input" value={email} onChange={(e) => setEmail(e.target.value)} /></div>
          <div><label className="label" htmlFor="pw">Password</label><input id="pw" type="password" required minLength={6} className="input" value={password} onChange={(e) => setPassword(e.target.value)} /></div>
          <ErrorNote msg={err} />
          <button className="btn-primary w-full" disabled={busy}>{mode === "login" ? "Sign in" : "Create account"}</button>
          <button type="button" className="w-full text-sm text-white/50 transition hover:text-ember-300" onClick={() => setMode(mode === "login" ? "register" : "login")}>
            {mode === "login" ? "New here? Create an account" : "Have an account? Sign in"}
          </button>
        </form>
        <div className="flex items-center gap-3 text-xs text-white/30"><span className="h-px flex-1 bg-white/10" />or<span className="h-px flex-1 bg-white/10" /></div>
        <button className="btn-ghost w-full" onClick={guest} disabled={busy}>Continue as guest</button>
      </div>
    </div>
  );
}
