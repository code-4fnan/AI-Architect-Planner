"use client";
import type { Job } from "./types";

export const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return localStorage.getItem("ahp_token");
  } catch {
    return null;
  }
}

export function setToken(t: string | null) {
  try {
    if (t) localStorage.setItem("ahp_token", t);
    else localStorage.removeItem("ahp_token");
  } catch {
    /* storage unavailable */
  }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, msg: string) {
    super(msg);
    this.status = status;
  }
}

export async function api<T = any>(path: string, opts: RequestInit & { json?: unknown; auth?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers as Record<string, string>) };
  const token = getToken();
  if (token && opts.auth !== false) headers["Authorization"] = `Bearer ${token}`;
  let body = opts.body;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  }
  const res = await fetch(`${API}${path}`, { ...opts, headers, body });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* not json */
    }
    if (res.status === 401) setToken(null);
    throw new ApiError(res.status, msg);
  }
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : (res as unknown)) as T;
}

export async function apiBlob(path: string, auth = true): Promise<Blob> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (auth && token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(`${API}${path}`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  return res.blob();
}

export async function download(path: string, filename: string, auth = true) {
  const blob = await apiBlob(path, auth);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** Follow a background job: WebSocket stream, falling back to polling. */
export function watchJob(jobId: string, onUpdate: (j: Job) => void): Promise<Job> {
  return new Promise((resolve, reject) => {
    let done = false;
    const finish = (j: Job) => {
      if (done) return;
      done = true;
      onUpdate(j);
      j.status === "done" ? resolve(j) : reject(new Error(j.error || "Job failed"));
    };
    const poll = async () => {
      while (!done) {
        try {
          const j = await api<Job>(`/jobs/${jobId}`);
          if (j.status === "done" || j.status === "error") return finish(j);
          onUpdate(j);
        } catch (e) {
          if (!done) {
            done = true;
            reject(e);
          }
          return;
        }
        await new Promise((r) => setTimeout(r, 800));
      }
    };
    try {
      const ws = new WebSocket(`${API.replace(/^http/, "ws")}/jobs/${jobId}/stream`);
      let gotMessage = false;
      ws.onmessage = (ev) => {
        gotMessage = true;
        const j = JSON.parse(ev.data) as Job;
        if (j.status === "done" || j.status === "error") {
          // fetch the authoritative result (stream is unauthenticated, result comes from REST)
          api<Job>(`/jobs/${jobId}`).then(finish).catch(() => finish(j));
          ws.close();
        } else onUpdate(j);
      };
      ws.onerror = () => {
        if (!gotMessage) poll();
      };
      ws.onclose = () => {
        if (!done && !gotMessage) poll();
      };
    } catch {
      poll();
    }
  });
}
