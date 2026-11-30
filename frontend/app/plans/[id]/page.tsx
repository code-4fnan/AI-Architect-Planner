"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, download, watchJob } from "@/lib/api";
import type { Job, Plan, PlanSummary, Requirements } from "@/lib/types";
import { floorName, inr, sqft } from "@/lib/units";
import { diffPlans, highlights, HIGHLIGHT_COLOR, type RoomChange } from "@/lib/diff";
import PlanSvg from "@/components/PlanSvg";
import CostPanel from "@/components/CostPanel";
import EditChat from "@/components/EditChat";
import GeneratingCard from "@/components/GeneratingCard";
import { Disclaimer, ErrorNote, ScoreBars, ScoreRing, useAuth } from "@/components/ui";

const HouseViewer = dynamic(() => import("@/components/HouseViewer"), {
  ssr: false,
  loading: () => <div className="skeleton h-full w-full" />,
});

type Tab = "chat" | "insights" | "cost" | "versions";

export default function PlanPage() {
  const ready = useAuth();
  const router = useRouter();
  const { id } = useParams<{ id: string }>();
  const [plan, setPlan] = useState<Plan | null>(null);
  const [req, setReq] = useState<Requirements | null>(null);
  const [summary, setSummary] = useState<PlanSummary | null>(null);
  const [versions, setVersions] = useState<PlanSummary[]>([]);
  const [level, setLevel] = useState(0);
  const [view, setView] = useState<"3d" | "2d" | "compare">("3d");
  const [parent, setParent] = useState<{ plan: Plan; summary: PlanSummary } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("chat");
  const [editMode, setEditMode] = useState(false);
  const [furniture, setFurniture] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [share, setShare] = useState<string | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  // chat + details live in a slide-in drawer so the house gets the whole stage
  const [panel, setPanel] = useState(false);
  const exportRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    const r = await api(`/plans/${id}`);
    setPlan(r.plan);
    setReq(r.requirements);
    setSummary(r.summary);
    setVersions(await api(`/plans/${id}/versions`));
    // the version this one was edited from, for "what changed" and the side-by-side comparison
    if (r.summary?.parent_plan_id) {
      api(`/plans/${r.summary.parent_plan_id}`).then((pr) => setParent({ plan: pr.plan, summary: pr.summary })).catch(() => setParent(null));
    } else setParent(null);
  }, [id]);

  useEffect(() => {
    if (ready) load().catch((e) => setErr(e.message));
  }, [ready, load]);

  useEffect(() => {
    const close = (e: MouseEvent) => { if (!exportRef.current?.contains(e.target as Node)) setExportOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const goTo = (newId: string) => router.push(`/plans/${newId}`);

  const runJob = async (jobId: string) => {
    try {
      const done = await watchJob(jobId, setJob);
      setJob(null);
      if (done.result?.plan_id) goTo(done.result.plan_id);
      else setErr(`That change didn't fit: ${(done.result?.problems || []).join("; ")}`);
    } catch (e) {
      setJob(null);
      setErr((e as Error).message);
    }
  };

  // a floating button on the stage to reopen the panel
  const openChat = () => { setTab("chat"); setPanel(true); };

  const onRectChange = async (roomId: string, rect: [number, number, number, number]) => {
    setErr(null);
    const r = await api(`/plans/${id}/edit`, { method: "POST", json: { ops: [{ op: "fix_rect", room: roomId, rect }] } });
    if (r.job_id) runJob(r.job_id);
  };

  /** One-click edits from the room card in the 3D view. */
  const onRoomAction = async (ops: object[], instruction: string) => {
    setErr(null);
    setNotice(null);
    try {
      const r = await api(`/plans/${id}/edit`, { method: "POST", json: { ops, instruction } });
      if (r.job_id) runJob(r.job_id);
      else setNotice(r.message || "Nothing to change.");
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  const onBudgetOption = async (action: string, value: unknown) => {
    const r = await api(`/plans/${id}/budget-option`, { method: "POST", json: { action, value } });
    runJob(r.job_id);
  };

  const doShare = async () => {
    const r = await api(`/plans/${id}/share`, { method: "POST" });
    const url = `${location.origin}/share/${r.token}`;
    setShare(url);
    try { await navigator.clipboard.writeText(url); } catch { /* clipboard blocked */ }
  };
  const unshare = async () => {
    await api(`/plans/${id}/share`, { method: "DELETE" });
    setShare(null);
  };

  if (!plan || !req || !summary) {
    return (
      <div className="mx-auto max-w-[1500px] space-y-4 px-5 py-8">
        {err ? <ErrorNote msg={err} /> : <><div className="skeleton h-12 w-80" /><div className="skeleton h-[70vh]" /></>}
      </div>
    );
  }
  const floor = plan.floors[Math.min(level, plan.floors.length - 1)];
  const changes: RoomChange[] = parent ? diffPlans(parent.plan, plan) : [];
  const beforeFloor = parent ? parent.plan.floors[Math.min(level, parent.plan.floors.length - 1)] : null;
  const sel = floor.rooms.find((r) => r.id === selected);
  const rooms = plan.floors.reduce((n, f) => n + f.rooms.length, 0);

  const exports: [string, string, string][] = [
    ["PDF drawing set", "A3 sheets with dimensions", `pdf`],
    ["DXF for AutoCAD", "Layered CAD file", `dxf`],
    ["SVG of this floor", floorName(level), `svg`],
    ["3D model (.glb)", "Opens in Blender, SketchUp…", `glb`],
  ];
  const doExport = (fmt: string) => {
    setExportOpen(false);
    const ext = fmt === "glb" ? "glb" : fmt;
    const q = fmt === "svg" ? `format=svg&floor=${level}` : `format=${fmt}`;
    download(`/plans/${id}/export?${q}`, `house-plan-${id}${fmt === "svg" ? `-floor${level}` : ""}.${ext}`).catch((e) => setErr(e.message));
  };

  return (
    <div className="mx-auto max-w-[1800px] space-y-4 px-4 py-5">
      {/* header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-center gap-4">
          <ScoreRing value={summary.overall} size={64} label="score" />
          <div>
            <Link href={`/projects/${summary.project_id}`} className="text-xs text-white/45 transition hover:text-ember-300">← All options</Link>
            <h1 className="text-3xl md:text-4xl">
              {summary.kind === "edit" ? <>Version {summary.version}</> : <>Option {summary.rank}</>}
              {summary.instruction && <span className="ml-3 align-middle font-sans text-sm text-white/40">“{summary.instruction}”</span>}
            </h1>
            <div className="mt-1 flex flex-wrap gap-1.5 text-xs">
              {[`${req.bhk} BHK`, plan.floors.length === 1 ? "Ground floor" : `G+${plan.floors.length - 1}`, `${sqft(plan.cost.builtup_m2)} ft² built-up`,
                `${rooms} spaces`, inr(plan.cost.total_inr)].map((t) => (
                <span key={t} className="rounded-full border border-white/10 bg-white/[0.03] px-2.5 py-1 text-white/70">{t}</span>
              ))}
              <span className={`rounded-full px-2.5 py-1 ${plan.checks.compliant ? "bg-emerald-400/10 text-emerald-300" : "bg-red-400/10 text-red-300"}`}>
                {plan.checks.compliant ? "✓ Bylaw compliant" : "Has issues"}
              </span>
            </div>
          </div>
        </div>
        <div className="flex gap-2">
          <div className="relative" ref={exportRef}>
            <button className="btn-ghost" onClick={() => setExportOpen((o) => !o)}>Export ▾</button>
            {exportOpen && (
              <div className="glass absolute right-0 z-30 mt-2 w-64 p-1.5">
                {exports.map(([t, d, f]) => (
                  <button key={f} className="block w-full rounded-xl px-3 py-2 text-left transition hover:bg-white/[0.06]" onClick={() => doExport(f)}>
                    <div className="text-sm text-white">{t}</div>
                    <div className="text-xs text-white/40">{d}</div>
                  </button>
                ))}
              </div>
            )}
          </div>
          <button className="btn-ghost" onClick={doShare}>Share</button>
          <button className={panel ? "btn-ghost" : "btn-primary"} onClick={() => setPanel((v) => !v)}>
            {panel ? "Hide panel" : "✦ Edit & details"}
          </button>
        </div>
      </div>

      {share && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-ember-400/25 bg-ember-400/[0.07] p-3 text-sm">
          <span className="text-white/80">Read-only link copied: <a className="text-ember-300 underline" href={share} target="_blank" rel="noreferrer">{share}</a></span>
          <button className="chip" onClick={unshare}>Revoke link</button>
        </div>
      )}
      <ErrorNote msg={err} />
      {notice && (
        <div className="flex items-start justify-between gap-3 rounded-2xl border border-white/10 bg-white/[0.04] p-3.5 text-sm text-white/80">
          <span>{notice}</span>
          <button className="text-white/40 hover:text-white" onClick={() => setNotice(null)} aria-label="Dismiss">✕</button>
        </div>
      )}
      {parent && !job && (
        <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-white/[0.07] bg-white/[0.03] p-3">
          <span className="mr-1 text-xs font-medium uppercase tracking-[0.16em] text-white/45">
            What changed from v{parent.summary.version}
          </span>
          {changes.length === 0 && <span className="text-sm text-white/55">Same layout; only details changed.</span>}
          {changes.slice(0, 6).map((c) => {
            const k = c.kinds.includes("added") ? "added" : c.kinds.includes("removed") ? "removed" : "changed";
            return (
              <span key={c.id} className="flex items-center gap-1.5 rounded-full border border-white/10 px-2.5 py-1 text-xs text-white/80">
                <span className="h-2 w-2 rounded-full" style={{ background: HIGHLIGHT_COLOR[k] }} />{c.text}
              </span>
            );
          })}
          {changes.length > 6 && <span className="text-xs text-white/45">+{changes.length - 6} more</span>}
          <button className={`ml-auto ${view === "compare" ? "chip-on" : "chip"}`} onClick={() => setView(view === "compare" ? "3d" : "compare")}>
            {view === "compare" ? "Back to 3D" : "⇆ Compare side by side"}
          </button>
        </div>
      )}
      {job && <GeneratingCard job={job} title="Redoing the plan" aspect={plan.envelope.plot.width_mm / plan.envelope.plot.depth_mm} />}

      <div className="relative">
        {/* stage */}
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="seg">
              <button className={view === "3d" ? "seg-on" : ""} onClick={() => setView("3d")}>3D house</button>
              <button className={view === "2d" ? "seg-on" : ""} onClick={() => setView("2d")}>2D plan</button>
              {parent && <button className={view === "compare" ? "seg-on" : ""} onClick={() => setView("compare")}>Compare</button>}
            </div>
            {view === "compare" && plan.floors.length > 1 && (
              <div className="seg">
                {plan.floors.map((f) => (
                  <button key={f.level} className={level === f.level ? "seg-on" : ""} onClick={() => setLevel(f.level)}>{floorName(f.level)}</button>
                ))}
              </div>
            )}
            {view === "2d" && (
              <div className="flex flex-wrap gap-2">
                {plan.floors.length > 1 && (
                  <div className="seg">
                    {plan.floors.map((f) => (
                      <button key={f.level} className={level === f.level ? "seg-on" : ""} onClick={() => { setLevel(f.level); setSelected(null); }}>
                        {floorName(f.level)}
                      </button>
                    ))}
                  </div>
                )}
                <div className="seg">
                  <button className={furniture && !editMode ? "seg-on" : ""} onClick={() => setFurniture((f) => !f)}>Furniture</button>
                  <button className={editMode ? "seg-on" : ""} onClick={() => { setEditMode((e) => !e); setSelected(null); }}>
                    {editMode ? "Done" : "Drag to edit"}
                  </button>
                </div>
              </div>
            )}
            {!panel && <button className="chip" onClick={openChat}>✦ Ask for a change</button>}
          </div>

          {view === "compare" && parent && beforeFloor ? (
            <div className="space-y-3">
              <div className="grid gap-3 lg:grid-cols-2">
                {([["before", `Before · v${parent.summary.version}`, parent.plan, beforeFloor], ["after", `After · v${summary.version}`, plan, floor]] as const).map(([side, title, pl, fl]) => (
                  <div key={side} className="paper overflow-hidden p-3">
                    <div className="flex items-center justify-between px-2 pt-1 text-sm font-semibold text-night-900">
                      <span>{title}</span>
                      <span className="text-xs font-normal text-night-900/50">{sqft(pl.cost.builtup_m2)} ft² · {inr(pl.cost.total_inr)} · score {Math.round(pl.scores.overall)}</span>
                    </div>
                    <PlanSvg floor={fl} envelope={pl.envelope} highlight={highlights(changes, side)} className="h-[calc(100vh-290px)] min-h-[440px] w-full" />
                  </div>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-4 px-1 text-xs text-white/55">
                {([["added", "Added"], ["changed", "Moved or resized"], ["removed", "Removed"]] as const).map(([k, l]) => (
                  <span key={k} className="flex items-center gap-1.5"><span className="h-3 w-3 rounded" style={{ background: HIGHLIGHT_COLOR[k] }} />{l}</span>
                ))}
                {changes.filter((c) => (c.afterFloor ?? c.beforeFloor) !== level && (c.beforeFloor ?? c.afterFloor) !== level).length > 0 && (
                  <span className="text-white/40">Some changes are on another floor; switch floors above.</span>
                )}
              </div>
            </div>
          ) : view === "3d" ? (
            <HouseViewer key={id} plan={plan} onRoomAction={job ? undefined : onRoomAction}
              className="h-[calc(100vh-150px)] min-h-[560px] rounded-3xl border border-white/[0.07]" />
          ) : (
            <div className="paper overflow-hidden p-3">
              <PlanSvg floor={floor} envelope={plan.envelope} editable={editMode && !job} selected={selected} showFurniture={furniture && !editMode}
                onSelect={setSelected} onRectChange={onRectChange} className="h-[calc(100vh-180px)] min-h-[520px] w-full" />
              {editMode && (
                <p className="px-3 pb-1 text-xs text-night-900/60">
                  Click a room, then drag it or its handles. When you let go, the solver redoes the plan around your change and checks every rule again.
                  {sel && <> Selected: <b>{sel.label}</b> ({sqft((sel.w * sel.h) / 1e6)} ft²).</>}
                </p>
              )}
            </div>
          )}
        </div>

        {/* sidebar */}
        <aside className={`glass fixed right-4 top-[72px] z-40 flex h-[calc(100vh-88px)] w-[430px] max-w-[calc(100vw-2rem)] flex-col p-0 transition-transform duration-300 ease-out ${panel ? "translate-x-0" : "pointer-events-none translate-x-[115%]"}`}
          aria-hidden={!panel}>
          <div className="flex items-center gap-1 border-b border-white/[0.06] p-2">
            {([["chat", "Edit by chat"], ["insights", "Insights"], ["cost", "Cost"], ["versions", `Versions${versions.length > 1 ? ` · ${versions.length}` : ""}`]] as [Tab, string][]).map(([k, l]) => (
              <button key={k} onClick={() => setTab(k)}
                className={`flex-1 rounded-xl px-2 py-2 text-xs font-medium transition ${tab === k ? "bg-white/[0.08] text-white" : "text-white/45 hover:text-white/80"}`}>
                {l}
              </button>
            ))}
            <button className="ml-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white/50 transition hover:bg-white/10 hover:text-white"
              onClick={() => setPanel(false)} aria-label="Close panel">✕</button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-5">
            {tab === "chat" && <EditChat planId={id} onNewPlan={goTo} />}
            {tab === "insights" && (
              <div className="space-y-6">
                <div>
                  <div className="label">How this plan scores</div>
                  <ScoreBars scores={plan.scores} />
                </div>
                <div className={`rounded-2xl p-4 text-sm ${plan.checks.compliant ? "bg-emerald-400/[0.07] text-emerald-200" : "bg-red-400/10 text-red-200"}`}>
                  <div className="font-medium">{plan.checks.compliant ? "Passes every bylaw and circulation check." : "This plan has issues:"}</div>
                  {!plan.checks.compliant && <ul className="mt-2 list-disc space-y-1 pl-5">{plan.checks.issues.map((i, k) => <li key={k}>{i}</li>)}</ul>}
                  <div className="mt-1 text-xs opacity-70">Requirement coverage {Math.round(plan.checks.requirement_coverage * 100)}%</div>
                </div>
                {typeof plan.scores.quality === "number" && (
                  <div>
                    <div className="label">Design checks</div>
                    {(plan.scores.design_issues || []).length === 0 && (plan.scores.design_notes || []).length === 0 ? (
                      <div className="rounded-xl bg-emerald-400/[0.07] p-3 text-sm text-emerald-200">
                        ✓ Passes every design check: room proportions, furniture fits, windows, attached baths, toilet and pooja placement.
                      </div>
                    ) : (
                      <ul className="space-y-1.5 text-sm">
                        {(plan.scores.design_issues || []).map((d, k) => (
                          <li key={`i${k}`} className="flex gap-2 text-red-200"><span>●</span>{d}</li>
                        ))}
                        {(plan.scores.design_notes || []).map((d, k) => (
                          <li key={`n${k}`} className="flex gap-2 text-amber-100/80"><span className="text-amber-300">○</span>{d}</li>
                        ))}
                      </ul>
                    )}
                    {((plan.scores.design_issues || []).length > 0 || (plan.scores.design_notes || []).length > 0) && (
                      <p className="mt-2 text-xs text-white/40">Tell the chat what to change, for example &ldquo;keep the pooja away from the toilet&rdquo; or &ldquo;make the dining room bigger&rdquo;.</p>
                    )}
                  </div>
                )}
                {plan.scores.notes && plan.scores.notes.filter((n) => !n.startsWith("Fix:") && !(plan.scores.design_notes || []).includes(n)).length > 0 && (
                  <div>
                    <div className="label">Notes</div>
                    <ul className="space-y-2 text-sm text-white/65">
                      {plan.scores.notes.filter((n) => !n.startsWith("Fix:") && !(plan.scores.design_notes || []).includes(n)).map((n, k) => <li key={k} className="flex gap-2"><span className="text-ember-300">•</span>{n}</li>)}
                    </ul>
                  </div>
                )}
                <div>
                  <div className="label">Rooms</div>
                  <div className="space-y-3">
                    {plan.floors.map((f) => (
                      <div key={f.level}>
                        <div className="mb-1 text-xs text-white/40">{floorName(f.level)}</div>
                        <div className="grid grid-cols-2 gap-1.5">
                          {f.rooms.map((r) => (
                            <div key={r.id} className="flex justify-between rounded-lg bg-white/[0.03] px-2.5 py-1.5 text-xs">
                              <span className="truncate text-white/75">{r.label}</span>
                              <span className="tabular-nums text-white/40">{sqft((r.w * r.h) / 1e6)}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
            {tab === "cost" && <CostPanel planId={id} initial={plan.cost} onBudgetOption={onBudgetOption} />}
            {tab === "versions" && (
              versions.length <= 1 ? (
                <p className="text-sm text-white/50">This is the original. Every chat or drag edit saves a new version here, so you can always go back.</p>
              ) : (
                <ol className="relative space-y-1 border-l border-white/10 pl-4">
                  {versions.map((v) => (
                    <li key={v.id} className="relative">
                      <span className={`absolute -left-[21px] top-3 h-2.5 w-2.5 rounded-full ${v.id === id ? "bg-ember-300" : "bg-white/20"}`} />
                      <Link href={`/plans/${v.id}`} className={`block rounded-xl px-3 py-2 transition ${v.id === id ? "bg-white/[0.06]" : "hover:bg-white/[0.04]"}`}>
                        <div className="flex justify-between text-sm"><span className="text-white">v{v.version}</span><span className="tabular-nums text-white/50">{v.overall}/100</span></div>
                        <div className="truncate text-xs text-white/45">{v.instruction || "Original plan"}</div>
                      </Link>
                    </li>
                  ))}
                </ol>
              )
            )}
          </div>
        </aside>
      </div>
      <div className="pt-6"><Disclaimer /></div>
    </div>
  );
}
