"use client";
import { useEffect, useRef, useState } from "react";
import { api, watchJob } from "@/lib/api";
import type { Job } from "@/lib/types";
import { JobBar } from "./ui";

interface Msg { role: "user" | "agent"; text: string }

const EXAMPLES = [
  "Make the master bedroom bigger",
  "Move the kitchen to the south-east",
  "Two bedrooms on the ground floor",
  "Move the stairs outside the house",
  "Swap the dining and bedroom 2",
  "Add a study",
];

export default function EditChat({ planId, onNewPlan }: { planId: string; onNewPlan: (id: string) => void }) {
  // the conversation carries over when an edit opens the new version of the plan
  const [msgs, setMsgs] = useState<Msg[]>(() => {
    try {
      const saved = sessionStorage.getItem(`ahp_chat_${planId}`);
      if (saved) return JSON.parse(saved) as Msg[];
    } catch { /* storage unavailable */ }
    return [{ role: "agent", text: "Tell me what you'd like to change. I'll redo the plan and keep everything else as close as I can." }];
  });
  useEffect(() => {
    try { sessionStorage.setItem(`ahp_chat_${planId}`, JSON.stringify(msgs.slice(-30))); } catch { /* storage unavailable */ }
  }, [msgs, planId]);
  const [text, setText] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const busy = !!job;
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [msgs]);

  const send = async (instruction: string) => {
    if (!instruction.trim() || busy) return;
    setMsgs((m) => [...m, { role: "user", text: instruction }]);
    setText("");
    try {
      const r = await api(`/plans/${planId}/edit`, { method: "POST", json: { instruction } });
      if (!r.understood || !r.job_id) {
        setMsgs((m) => [...m, { role: "agent", text: r.message }]);
        return;
      }
      setMsgs((m) => [...m, { role: "agent", text: `Got it. ${r.log.join(" ")} Redoing the plan…` }]);
      const done = await watchJob(r.job_id, setJob);
      setJob(null);
      if (done.result?.plan_id) {
        const issues: string[] = done.result.design_issues || [];
        const reply: Msg = {
          role: "agent",
          text: issues.length
            ? `Done, but it's a tight fit: ${issues.join("; ")}. If you'd like, ask me to make that room bigger or move something to another floor.`
            : "Done. This new version passes every design check.",
        };
        setMsgs((m) => {
          const next = [...m, reply];
          try { sessionStorage.setItem(`ahp_chat_${done.result.plan_id}`, JSON.stringify(next.slice(-30))); } catch { /* storage unavailable */ }
          return next;
        });
        onNewPlan(done.result.plan_id);
      } else {
        setMsgs((m) => [...m, { role: "agent", text: `I couldn't fit that: ${(done.result?.problems || []).join("; ")}` }]);
      }
    } catch (e) {
      setJob(null);
      setMsgs((m) => [...m, { role: "agent", text: `Something went wrong: ${(e as Error).message}` }]);
    }
  };

  return (
    <div className="flex h-full min-h-[440px] flex-col gap-3">
      <div className="flex-1 space-y-2.5 overflow-y-auto pr-1">
        {msgs.map((m, i) => (
          <div key={i} className={`flex animate-rise gap-2 ${m.role === "user" ? "justify-end" : ""}`}>
            {m.role === "agent" && (
              <span className="mt-1 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-ember-300 to-ember-500 text-[11px] text-night-950">✦</span>
            )}
            <div className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${m.role === "user" ? "rounded-br-md bg-ember-400 text-night-950" : "rounded-tl-md bg-white/[0.06] text-white/85"}`}>
              {m.text}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <JobBar job={job} />
      <div className="flex flex-wrap gap-1.5">
        {EXAMPLES.map((e) => (
          <button key={e} className="chip px-3 py-1 text-xs" disabled={busy} onClick={() => send(e)}>{e}</button>
        ))}
      </div>
      <form className="flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.04] p-1 pl-4 transition focus-within:border-ember-400/50"
        onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <input className="min-w-0 flex-1 bg-transparent text-sm text-white outline-none placeholder:text-white/30" placeholder="e.g. make the living room 10% bigger"
          value={text} onChange={(e) => setText(e.target.value)} disabled={busy} aria-label="Change to make" />
        <button className="flex h-9 w-9 items-center justify-center rounded-full bg-ember-400 text-night-950 transition hover:bg-ember-300 disabled:opacity-30" disabled={busy || !text.trim()} aria-label="Send">↑</button>
      </form>
    </div>
  );
}
