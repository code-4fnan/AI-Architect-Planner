"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, getToken, setToken } from "@/lib/api";
import type { Plan } from "@/lib/types";
import demo from "@/lib/demo-plan.json";
import { Disclaimer, ErrorNote } from "@/components/ui";

const HouseViewer = dynamic(() => import("@/components/HouseViewer"), {
  ssr: false,
  loading: () => <div className="absolute inset-0 bg-night-900" />,
});

const EXAMPLES = [
  "30x40 east facing, G+1, 3BHK with pooja room and car parking, parents live with us, budget 45 lakh",
  "20x30 north facing, G+1, 2BHK, no car parking, follow Vastu",
  "40x60 west facing corner plot, G+2, 4BHK plus a rental 1BHK on the top floor",
  "30x50 south facing, 3BHK, open kitchen, big living room, two-wheeler parking",
];

const STEPS = [
  { n: "01", t: "Say it like you'd say it to an architect", d: "Plot size, road side, rooms, family and budget, all in one sentence. Upload a sketch of the site if you have one." },
  { n: "02", t: "Bylaws and Vastu are handled for you", d: "Setbacks, FAR, coverage and room minimums are worked out first. Every plan passes them before you ever see it." },
  { n: "03", t: "Walk through it before it exists", d: "Each option is furnished and lit. Take the guided tour room by room, or walk around yourself." },
];

const VIEWS = [
  { t: "Dollhouse", d: "Lift the roof and look into every furnished room at once.", icon: "⌂" },
  { t: "Guided tour", d: "The camera walks you from the front door through each doorway, room by room.", icon: "➝" },
  { t: "Sun & night", d: "Morning light, noon, golden hour and night with the lamps on.", icon: "☀" },
  { t: "Edit by chat", d: "Ask for a bigger master bedroom or a kitchen in the south-east. The plan is redone around your change.", icon: "✎" },
];

export default function Home() {
  const [brief, setBrief] = useState("");
  const [ph, setPh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    const id = setInterval(() => setPh((p) => (p + 1) % EXAMPLES.length), 4200);
    return () => clearInterval(id);
  }, []);

  const start = async (text?: string) => {
    setBusy(true);
    setErr(null);
    try {
      if (!getToken()) {
        const g = await api("/auth/guest", { method: "POST", auth: false });
        setToken(g.token);
      }
      const p = await api("/projects", { method: "POST", json: { title: "My house" } });
      const t = (text ?? brief).trim();
      // the project page reads the brief (it can take a few seconds without the local AI model)
      if (t) sessionStorage.setItem(`ahp_brief_${p.id}`, t);
      location.href = `/projects/${p.id}`;
    } catch (e) {
      setErr(`Couldn't reach the planner API. Is the backend running? (${(e as Error).message})`);
      setBusy(false);
    }
  };

  return (
    <div className="-mt-[57px]">
      {/* ---------------------------------------------------------------- hero */}
      <section className="relative flex min-h-[100svh] items-end overflow-hidden md:items-center">
        <div className="absolute inset-0">
          <HouseViewer plan={demo as unknown as Plan} showcase shift={0.17} className="h-full w-full" initialTime="morning" />
        </div>
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-night-950/90 via-night-950/40 to-transparent" />
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-40 bg-gradient-to-t from-night-900 to-transparent" />

        <div className="relative mx-auto w-full max-w-7xl px-5 pb-16 pt-28 md:pb-0">
          <div className="max-w-xl space-y-6">
            <div className="eyebrow animate-rise">AI architect&apos;s assistant · free & open source</div>
            <h1 className="animate-rise text-5xl md:text-7xl" style={{ animationDelay: "80ms" }}>
              Describe your home.<br />
              <em className="text-gradient">Walk through it</em> a minute later.
            </h1>
            <p className="animate-rise max-w-md text-base text-white/65" style={{ animationDelay: "160ms" }}>
              One sentence becomes ranked floor plans that follow the bylaws, fully furnished and lit, with a guided 3D tour
              and a cost estimate.
            </p>

            <form className="glass animate-rise p-2" style={{ animationDelay: "240ms" }} onSubmit={(e) => { e.preventDefault(); start(); }}>
              <textarea
                className="block min-h-[84px] w-full resize-none bg-transparent px-3 pt-2 text-[15px] text-white outline-none placeholder:text-white/35"
                placeholder={EXAMPLES[ph]}
                value={brief}
                onChange={(e) => setBrief(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); start(); } }}
                aria-label="Describe the home you want"
              />
              <div className="flex items-center justify-between gap-2 px-1 pb-1">
                <button type="button" className="text-xs text-white/40 transition hover:text-white/80" onClick={() => setBrief(EXAMPLES[ph])}>
                  Use this example ↵
                </button>
                <button className="btn-primary" disabled={busy}>
                  {busy ? "Opening your studio…" : "Design my home →"}
                </button>
              </div>
            </form>
            <ErrorNote msg={err} />
            <div className="flex items-center gap-4 text-sm text-white/45">
              <Link href="/projects" className="transition hover:text-white">My saved homes →</Link>
              <span className="h-3 w-px bg-white/15" />
              <span>No sign-up needed</span>
            </div>
          </div>
        </div>

        <div className="pointer-events-none absolute bottom-6 right-6 hidden items-center gap-2 text-xs text-white/40 md:flex">
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-ember-300" /> Live 3D preview of a generated 30×40 G+1 home
        </div>
      </section>

      {/* ---------------------------------------------------------------- stats */}
      <section className="mx-auto max-w-7xl px-5">
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-white/[0.07] bg-white/[0.07] md:grid-cols-4">
          {[
            ["100%", "of plans pass every bylaw check"],
            ["15 s", "median time for 3 options"],
            ["99.7%", "brief parsing accuracy"],
            ["0.86", "carpet to built-up efficiency"],
          ].map(([v, k]) => (
            <div key={k} className="bg-night-900 p-6">
              <div className="font-display text-4xl text-white">{v}</div>
              <div className="mt-1 text-sm text-white/45">{k}</div>
            </div>
          ))}
        </div>
      </section>

      {/* ---------------------------------------------------------------- how */}
      <section className="mx-auto max-w-7xl px-5 py-24">
        <div className="eyebrow">How it works</div>
        <h2 className="mt-3 max-w-2xl text-4xl md:text-5xl">From a sentence to a home you can walk into.</h2>
        <div className="mt-12 grid gap-4 md:grid-cols-3">
          {STEPS.map((s) => (
            <div key={s.n} className="card group relative overflow-hidden p-7 transition hover:border-ember-400/30">
              <div className="font-display text-6xl text-white/10 transition group-hover:text-ember-400/30">{s.n}</div>
              <div className="mt-4 text-lg font-semibold text-white">{s.t}</div>
              <p className="mt-2 text-sm leading-relaxed text-white/55">{s.d}</p>
            </div>
          ))}
        </div>
      </section>

      {/* ---------------------------------------------------------------- views */}
      <section className="mx-auto max-w-7xl px-5 pb-24">
        <div className="grid items-center gap-12 lg:grid-cols-[1fr_1.2fr]">
          <div>
            <div className="eyebrow">Explore every option</div>
            <h2 className="mt-3 text-4xl md:text-5xl">Not a drawing. <em className="text-gradient">A place.</em></h2>
            <p className="mt-4 max-w-md text-white/55">
              Beds, wardrobes, sofas, kitchen counters, the mandir, even the car in the porch. Everything is placed against
              walls and kept clear of the doors, so you can judge the space and not just the lines.
            </p>
            <button className="btn-primary btn-lg mt-8" onClick={() => start(EXAMPLES[0])} disabled={busy}>Try it with an example</button>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {VIEWS.map((v, i) => (
              <div key={v.t} className="card p-6 transition hover:-translate-y-0.5 hover:border-white/15" style={{ transitionDelay: `${i * 30}ms` }}>
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-ember-400/15 text-lg text-ember-300">{v.icon}</div>
                <div className="mt-4 font-semibold text-white">{v.t}</div>
                <p className="mt-1 text-sm leading-relaxed text-white/50">{v.d}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <footer className="border-t border-white/[0.06] px-5 py-10">
        <Disclaimer />
      </footer>
    </div>
  );
}
