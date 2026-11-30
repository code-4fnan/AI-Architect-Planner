"use client";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, watchJob } from "@/lib/api";
import type { Envelope, Job, PlanSummary, PlotT, Project, Question, Requirements } from "@/lib/types";
import { FT, floorName, inr } from "@/lib/units";
import PlotForm from "@/components/PlotForm";
import PlanCard from "@/components/PlanCard";
import GeneratingCard from "@/components/GeneratingCard";
import { EnvelopeCard, PlotDiagram, RoomTable } from "@/components/RequirementsEditor";
import { Disclaimer, ErrorNote, Page, useAuth } from "@/components/ui";

type Fields = Record<string, any>;

const OPTION_TO_VALUE: Record<string, (o: string) => unknown> = {
  plot: (o) => {
    const [w, d] = o.replace(" ft", "").split("x").map(Number);
    return { width_mm: Math.round(w * FT), depth_mm: Math.round(d * FT) };
  },
  facing: (o) => ({ facing: o[0] }),
  bhk: (o) => ({ bhk: parseInt(o) }),
  floors: (o) => ({ floors: o.startsWith("Ground") ? 1 : parseInt(o.split("+")[1]) + 1 }),
  budget_inr: (o) => (o.startsWith("Not") ? { budget_inr: null } : { budget_inr: parseInt(o.replace(/\D/g, "")) * 100000 }),
  elderly: (o) => ({ elderly: o === "Yes" }),
  rental_unit: (o) => ({ rental_unit: o === "Yes" }),
};

export default function ProjectPage() {
  const ready = useAuth();
  const { id } = useParams<{ id: string }>();
  const [project, setProject] = useState<Project | null>(null);
  const [plot, setPlot] = useState<PlotT | null>(null);
  const [brief, setBrief] = useState("");
  const [fields, setFields] = useState<Fields>({});
  const [questions, setQuestions] = useState<Question[]>([]);
  const [source, setSource] = useState<string>("");
  const [req, setReq] = useState<Requirements | null>(null);
  const [env, setEnv] = useState<Envelope | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [plans, setPlans] = useState<PlanSummary[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState("");
  const [advanced, setAdvanced] = useState(false);
  const [sketchMsg, setSketchMsg] = useState<string | null>(null);
  const plansRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    const p = await api<Project>(`/projects/${id}`);
    setProject(p);
    setTitle(p.title);
    setBrief(p.brief_text || "");
    setFields(p.brief_fields || {});
    if (p.plot?.width_mm)
      setPlot({ facing: "E", road_width_mm: 9000, corner: false, city: "bengaluru", ...p.plot } as PlotT);
    if (p.has_requirements) {
      const r = await api(`/projects/${id}/requirements`);
      setReq(r.requirements);
      setEnv(r.envelope);
      setProblems(r.problems);
    }
    if (p.plans) setPlans(await api(`/projects/${id}/plans`));
  }, [id]);

  const [autoRan, setAutoRan] = useState(false);
  const [genFail, setGenFail] = useState<string | null>(null);
  useEffect(() => {
    if (ready) load().catch((e) => setErr(e.message));
  }, [ready, load]);

  const savePlot = async (p: PlotT | null = plot) => {
    if (!p) return;
    await api(`/projects/${id}`, { method: "PATCH", json: { title, plot: p } });
  };

  const understand = async (text?: string) => {
    setBusy(true);
    setErr(null);
    try {
      await savePlot();
      const r = await api(`/projects/${id}/brief`, { method: "POST", json: { text: text ?? (brief || "house") } });
      setFields(r.fields);
      setQuestions(r.questions);
      setSource(r.source);
      const f = r.fields;
      if (f.width_mm && f.depth_mm)
        setPlot((p) => ({
          width_mm: f.width_mm, depth_mm: f.depth_mm, facing: f.facing || p?.facing || "E",
          road_width_mm: f.road_width_mm || p?.road_width_mm || 9000, corner: f.corner ?? p?.corner ?? false, city: "bengaluru",
        }));
    } catch (e) {
      setErr((e as Error).message);
    }
    setBusy(false);
  };

  const uploadSketch = async (f: File) => {
    setSketchMsg("Reading your sketch…");
    const fd = new FormData();
    fd.append("file", f);
    try {
      const r = await api(`/projects/${id}/sketch`, { method: "POST", body: fd });
      if (r.width_mm) {
        setSketchMsg(`Read ${Math.round(r.width_mm / FT)} × ${Math.round(r.depth_mm / FT)} ft (${r.source}). Check the plot form below.`);
        await load();
      } else setSketchMsg(r.error || "Couldn't read dimensions from the sketch.");
    } catch (e) {
      setSketchMsg((e as Error).message);
    }
  };

  const answer = (q: Question, opt: string) => {
    const patch = OPTION_TO_VALUE[q.field]?.(opt) as Fields;
    setFields((f) => ({ ...f, ...patch }));
    setQuestions((qs) => qs.filter((x) => x.field !== q.field));
  };

  const buildProgram = async (customReq?: Requirements, patch?: Fields) => {
    setBusy(true);
    setErr(null);
    try {
      if (!customReq) await savePlot();
      const plotFields = plot ? { width_mm: plot.width_mm, depth_mm: plot.depth_mm, facing: plot.facing, road_width_mm: plot.road_width_mm, corner: plot.corner, city: plot.city } : {};
      const body = customReq ? { requirements: customReq } : { fields: { ...fields, ...plotFields, ...(patch || {}) } };
      const r = await api(`/projects/${id}/requirements`, { method: "PUT", json: body });
      setReq(r.requirements);
      setEnv(r.envelope);
      setProblems(r.problems);
    } catch (e) {
      setErr((e as Error).message);
    }
    setBusy(false);
  };

  const generate = async () => {
    setErr(null);
    try {
      const { job_id } = await api(`/projects/${id}/generate`, { method: "POST", json: { n: 3 } });
      const done = await watchJob(job_id, setJob);
      setJob(null);
      if (!done.result.plan_ids.length) setGenFail(done.result.problems.join("; ") || "No layout fits these rooms");
      else setGenFail(null);
      setPlans(await api(`/projects/${id}/plans`));
      setTimeout(() => plansRef.current?.scrollIntoView({ behavior: "smooth" }), 100);
    } catch (e) {
      setJob(null);
      setErr((e as Error).message);
    }
  };

  // coming from the landing page with a brief: read it straight away so the questions show up
  useEffect(() => {
    if (!project || autoRan) return;
    setAutoRan(true);
    const key = `ahp_brief_${id}`;
    const pending = sessionStorage.getItem(key);
    if (pending && !project.has_requirements) {
      sessionStorage.removeItem(key);
      setBrief(pending);
      understand(pending);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project]);

  if (!project) return <Page><div className="skeleton h-12 w-72" /><div className="skeleton mt-6 h-96" /></Page>;

  const F = (k: string) => fields[k];
  const setF = (k: string, v: unknown) => setFields((f) => ({ ...f, [k]: v }));
  const toggles: [string, string, string][] = [
    ["pooja", "Pooja room", "🪔"], ["parking", "Car parking", "🚗"], ["study", "Study", "📚"], ["rental_unit", "Rental 1BHK", "🔑"], ["elderly", "Elderly parents", "🧓"],
  ];
  const step = plans.length ? 3 : req ? 2 : 1;
  const blockers = problems.filter((p) => /need at least|too small|floors requested/.test(p));
  const blocked = blockers.length > 0;
  // one-click ways out when the room list doesn't fit what the bylaws allow
  const fixes: { label: string; patch: Fields }[] = [];
  if (req && env) {
    if (blockers.some((b) => /floors requested/.test(b))) fixes.push({ label: env.max_floors === 1 ? "Ground floor only" : `Use G+${env.max_floors - 1}`, patch: { floors: env.max_floors } });
    if (blockers.some((b) => /need at least/.test(b)) || genFail) {
      if (req.rooms.some((r) => r.type === "study")) fixes.push({ label: "No study", patch: { study: false } });
      if (req.floors < env.max_floors) fixes.push({ label: `Add a floor (G+${req.floors})`, patch: { floors: req.floors + 1 } });
      if (req.bhk > 1) fixes.push({ label: `${req.bhk - 1} BHK instead of ${req.bhk}`, patch: { bhk: req.bhk - 1 } });
      if (req.rooms.some((r) => r.type === "parking")) fixes.push({ label: "No car parking", patch: { parking: false } });
      if (req.rental_unit) fixes.push({ label: "No rental unit", patch: { rental_unit: false } });
      if (req.rooms.some((r) => r.type === "pooja")) fixes.push({ label: "Pooja as a niche, not a room", patch: { pooja: false } });
    }
  }
  const applyFix = (patch: Fields) => {
    setGenFail(null);
    setFields((f) => ({ ...f, ...patch }));
    buildProgram(undefined, patch);
  };
  const plainBlocker = (b: string) =>
    b.replace(/^Floor (\d+): rooms need at least ([\d.]+) m2 but only ([\d.]+) m2 can be built per floor$/,
      (_, f, need, cap) => `The ${floorName(+f).toLowerCase()} needs about ${Math.round(+need * 10.764)} ft² of rooms, but the bylaws only allow ${Math.round(+cap * 10.764)} ft² per floor on this plot.`);
  const STEPS = ["Your brief", "Bylaws & rooms", "Pick a plan"];

  return (
    <Page>
      {/* header */}
      <div className="flex flex-wrap items-end justify-between gap-6">
        <div className="min-w-0 flex-1">
          <div className="eyebrow">Project</div>
          <input className="mt-1 w-full bg-transparent font-display text-4xl text-white outline-none md:text-5xl" value={title}
            onChange={(e) => setTitle(e.target.value)} onBlur={() => api(`/projects/${id}`, { method: "PATCH", json: { title } })} aria-label="Project title" />
        </div>
        <ol className="flex flex-wrap items-center gap-2 text-xs">
          {STEPS.map((t, i) => {
            const n = i + 1;
            const done = n < step || (n === 3 && plans.length > 0);
            const on = n === step && !done;
            return (
              <li key={t} className="flex items-center gap-2">
                <span className={`flex items-center gap-2 rounded-full border px-3 py-1.5 ${on ? "border-ember-400/60 bg-ember-400/10 text-ember-300" : done ? "border-white/10 text-white/70" : "border-white/[0.06] text-white/35"}`}>
                  <span className={`flex h-5 w-5 items-center justify-center rounded-full text-[10px] font-bold ${done ? "bg-ember-400 text-night-950" : on ? "bg-ember-400/20" : "bg-white/5"}`}>{done ? "✓" : n}</span>
                  {t}
                </span>
                {i < 2 && <span className="h-px w-4 bg-white/10" />}
              </li>
            );
          })}
        </ol>
      </div>
      <div className="mt-6"><ErrorNote msg={err} /></div>

      {/* ------------------------------------------------ 1 · brief */}
      <section className="mt-6 grid gap-5 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <div className="card space-y-6 p-6">
          <div>
            <div className="eyebrow">Step 1</div>
            <h2 className="mt-1 text-3xl">Tell me about your home</h2>
          </div>
          <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-2 transition focus-within:border-ember-400/50">
            <textarea id="brief" className="block min-h-28 w-full resize-none bg-transparent px-3 pt-2 text-[15px] text-white outline-none placeholder:text-white/30"
              value={brief} onChange={(e) => setBrief(e.target.value)} aria-label="Describe the home you want"
              placeholder="e.g. 30x40 east facing, G+1, 3BHK with pooja room and car parking, parents live with us, budget 45 lakh, follow Vastu" />
            <div className="flex flex-wrap items-center justify-between gap-2 px-1 pb-1">
              <label className="cursor-pointer rounded-full px-3 py-1.5 text-xs text-white/50 transition hover:bg-white/5 hover:text-white">
                📎 Upload plot sketch
                <input type="file" accept="image/*,.pdf" className="hidden" onChange={(e) => e.target.files?.[0] && uploadSketch(e.target.files[0])} />
              </label>
              <button className="btn-primary" onClick={() => understand()} disabled={busy}>{busy ? "Reading your brief…" : "✦ Understand my brief"}</button>
            </div>
          </div>
          {(sketchMsg || source) && (
            <div className="space-y-1 text-xs text-white/45">
              {sketchMsg && <div>{sketchMsg}</div>}
              {source && <div>Read by: {source === "rules" ? "the built-in parser (start Ollama to use the AI model)" : "the local AI model + parser"}</div>}
            </div>
          )}

          {questions.length > 0 && (
            <div className="space-y-4 rounded-2xl border border-ember-400/25 bg-ember-400/[0.06] p-5">
              <div className="flex items-center gap-2 text-sm font-semibold text-ember-300"><span>✦</span> A few quick questions</div>
              {questions.map((q) => (
                <div key={q.field} className="animate-rise">
                  <div className="mb-2 text-sm text-white/85">{q.question}</div>
                  <div className="flex flex-wrap gap-2">{q.options.map((o) => <button key={o} className="chip" onClick={() => answer(q, o)}>{o}</button>)}</div>
                </div>
              ))}
            </div>
          )}

          <div className="grid gap-5 border-t border-white/[0.06] pt-6 sm:grid-cols-2">
            <div>
              <span className="label">Bedrooms</span>
              <div className="flex flex-wrap gap-1.5">{[1, 2, 3, 4].map((n) => <button key={n} className={F("bhk") === n ? "chip-on" : "chip"} onClick={() => setF("bhk", n)}>{n} BHK</button>)}</div>
            </div>
            <div>
              <span className="label">Floors</span>
              <div className="flex gap-1.5">{[1, 2, 3].map((n) => <button key={n} className={F("floors") === n ? "chip-on" : "chip"} onClick={() => setF("floors", n)}>{n === 1 ? "Ground" : `G+${n - 1}`}</button>)}</div>
            </div>
            <div>
              <span className="label">Budget (₹ lakh)</span>
              <input type="number" className="input" value={F("budget_inr") ? F("budget_inr") / 1e5 : ""} placeholder="optional"
                onChange={(e) => setF("budget_inr", e.target.value ? Math.round(+e.target.value * 1e5) : null)} />
            </div>
            <div>
              <span className="label">Vastu</span>
              <div className="flex gap-1.5">{(["none", "preferred", "strict"] as const).map((v) => (
                <button key={v} className={(F("vastu") || "preferred") === v ? "chip-on" : "chip"} onClick={() => setF("vastu", v)}>{v[0].toUpperCase() + v.slice(1)}</button>
              ))}</div>
            </div>
            <div className="sm:col-span-2">
              <span className="label">Include</span>
              <div className="flex flex-wrap gap-1.5">
                {toggles.map(([k, label, icon]) => {
                  const on = k === "pooja" || k === "parking" ? F(k) !== false : !!F(k);
                  return <button key={k} className={on ? "chip-on" : "chip"} onClick={() => setF(k, !on)}><span className="mr-1">{icon}</span>{label}</button>;
                })}
              </div>
            </div>
            <div className="sm:col-span-2">
              <span className="label">Finish level</span>
              <div className="grid grid-cols-3 gap-2">
                {([["basic", "Basic", "Essential, durable"], ["standard", "Standard", "Most homes"], ["premium", "Premium", "Stone, teak, more"]] as const).map(([v, t, d]) => {
                  const on = (F("finish_level") || "standard") === v;
                  return (
                    <button key={v} onClick={() => setF("finish_level", v)}
                      className={`rounded-xl border px-3 py-2.5 text-left transition ${on ? "border-ember-400/60 bg-ember-400/10" : "border-white/10 hover:border-white/25"}`}>
                      <div className={`text-sm font-medium ${on ? "text-ember-300" : "text-white"}`}>{t}</div>
                      <div className="text-[11px] text-white/40">{d}</div>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>

        <div className="card flex flex-col gap-5 p-6">
          <div>
            <div className="eyebrow">Your plot</div>
            <h2 className="mt-1 text-3xl">Site</h2>
          </div>
          <PlotForm key={plot ? `${plot.width_mm}-${plot.depth_mm}-${plot.facing}` : "new"} initial={plot || undefined} onChange={setPlot} />
          <div className="flex flex-1 items-center justify-center rounded-2xl border border-white/[0.06] bg-night-950/40 p-4">
            {plot ? <PlotDiagram plot={plot} env={env} className="max-h-80 w-full" /> : <div className="text-sm text-white/40">Enter a plot size to see it here.</div>}
          </div>
          <button className="btn-primary btn-lg w-full" onClick={() => buildProgram()} disabled={busy || !plot}>Check bylaws & plan the rooms →</button>
        </div>
      </section>

      {/* ------------------------------------------------ 2 · bylaws */}
      {req && env && (
        <section className="card mt-5 animate-rise space-y-6 p-6">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <div className="eyebrow">Step 2</div>
              <h2 className="mt-1 text-3xl">What the bylaws allow, and what we&apos;ll build</h2>
            </div>
            <div className="flex flex-wrap gap-1.5 text-xs">
              {[`${req.bhk} BHK`, req.floors === 1 ? "Ground" : `G+${req.floors - 1}`, `${req.rooms.length} spaces`, req.budget_inr ? `Budget ${inr(req.budget_inr)}` : ""]
                .filter(Boolean).map((t) => <span key={t} className="rounded-full border border-white/10 px-2.5 py-1 text-white/70">{t}</span>)}
            </div>
          </div>
          <EnvelopeCard env={env} problems={problems} />

          <div>
            <span className="label">Room program</span>
            <div className="grid gap-3 md:grid-cols-3">
              {Array.from({ length: req.floors }, (_, l) => (
                <div key={l} className="rounded-2xl border border-white/[0.06] bg-white/[0.02] p-3">
                  <div className="mb-2 text-xs text-white/40">{floorName(l)}</div>
                  <div className="flex flex-wrap gap-1.5">
                    {req.rooms.filter((r) => r.floor === l || r.type === "stair").map((r) => (
                      <span key={r.id} className="rounded-lg bg-white/[0.05] px-2 py-1 text-xs text-white/80">{r.label}</span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
          {req.notes?.length > 0 && (
            <ul className="space-y-1 text-sm text-white/50">{req.notes.map((n, i) => <li key={i} className="flex gap-2"><span className="text-ember-300">•</span>{n}</li>)}</ul>
          )}

          <div>
            <button className="text-sm text-ember-300 transition hover:text-ember-400" onClick={() => setAdvanced((a) => !a)}>
              {advanced ? "Hide room details ▴" : "Adjust individual rooms ▾"}
            </button>
            {advanced && (
              <div className="mt-3 space-y-3">
                <RoomTable req={req} onChange={setReq} />
                <button className="btn-ghost" onClick={() => buildProgram(req)} disabled={busy}>Save room changes</button>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-4 rounded-2xl bg-gradient-to-r from-ember-400/[0.12] to-transparent p-5">
            <button className="btn-primary btn-lg" onClick={generate} disabled={!!job || blocked}>
              {job ? "Designing…" : blocked ? "Fix the issue below first" : plans.length ? "↻ Generate again" : "✦ Design my best 3 plans"}
            </button>
            <span className="text-sm text-white/55">Usually 20–60 seconds. Every option is checked against the bylaws and an architect’s design rules, and only the best 3 are kept.</span>
          </div>
          {genFail && !blocked && !job && (
            <div className="animate-rise space-y-3 rounded-2xl border border-amber-400/25 bg-amber-400/[0.06] p-5">
              <div className="text-sm font-semibold text-amber-200">No layout fits all these rooms on this plot</div>
              <p className="text-sm text-amber-100/75">
                The rooms add up to less than the allowed area, but once walls, doors and the staircase are placed they can&apos;t all fit.
                Drop or shrink something and generate again.
              </p>
              {fixes.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {fixes.map((f) => <button key={f.label} className="chip" disabled={busy} onClick={() => applyFix(f.patch)}>{f.label}</button>)}
                </div>
              )}
            </div>
          )}
          {blocked && (
            <div className="animate-rise space-y-3 rounded-2xl border border-amber-400/25 bg-amber-400/[0.06] p-5">
              <div className="text-sm font-semibold text-amber-200">The generate button is off because the rooms don&apos;t fit yet</div>
              <ul className="space-y-1 text-sm text-amber-100/80">{blockers.map((b, i) => <li key={i}>• {plainBlocker(b)}</li>)}</ul>
              {fixes.length > 0 && (
                <div>
                  <div className="mb-2 text-xs text-white/50">Pick one to fix it (you can combine them):</div>
                  <div className="flex flex-wrap gap-2">
                    {fixes.map((f) => <button key={f.label} className="chip" disabled={busy} onClick={() => applyFix(f.patch)}>{f.label}</button>)}
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      )}
      {job && (
        <div className="mt-5">
          <GeneratingCard job={job} aspect={plot ? plot.width_mm / plot.depth_mm : 0.75} />
        </div>
      )}

      {/* ------------------------------------------------ 3 · options */}
      {plans.length > 0 && (
        <section ref={plansRef} className="mt-12 scroll-mt-24 space-y-5">
          <div>
            <div className="eyebrow">Step 3</div>
            <h2 className="mt-1 text-3xl md:text-4xl">Your options, best first</h2>
            <p className="mt-1 text-sm text-white/50">Open one to walk through it in 3D, edit it by chat and see the full cost.</p>
          </div>
          <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">{plans.map((p, i) => <PlanCard key={p.id} summary={p} best={i === 0} />)}</div>
        </section>
      )}
      <div className="mt-16"><Disclaimer /></div>
    </Page>
  );
}
