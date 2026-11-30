"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Plan, PlanSummary } from "@/lib/types";
import { inr, sqft } from "@/lib/units";
import PlanSvg from "./PlanSvg";
import { ScoreBars, ScoreRing } from "./ui";

/** One alternative in the compare view: paper thumbnails of every floor, scores and cost. */
export default function PlanCard({ summary, best }: { summary: PlanSummary; best?: boolean }) {
  const [plan, setPlan] = useState<Plan | null>(null);
  useEffect(() => {
    api(`/plans/${summary.id}`).then((r) => setPlan(r.plan)).catch(() => undefined);
  }, [summary.id]);
  return (
    <Link href={`/plans/${summary.id}`}
      className={`card group relative flex flex-col gap-4 p-5 transition duration-300 hover:-translate-y-1 hover:border-ember-400/40 hover:shadow-[0_30px_80px_-30px_rgba(245,181,68,0.35)] ${best ? "border-ember-400/30" : ""}`}>
      {best && <span className="absolute -top-2.5 left-5 rounded-full bg-ember-400 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-night-950">Best match</span>}
      <div className="flex items-center justify-between">
        <div>
          <div className="font-display text-2xl text-white">Option {summary.rank}</div>
          <div className="text-xs text-white/45">{summary.floors === 1 ? "Ground floor" : `G+${summary.floors - 1}`}{plan ? ` · ${sqft(plan.cost.builtup_m2)} ft²` : ""}</div>
        </div>
        <ScoreRing value={summary.overall} size={52} />
      </div>
      <div className="grid gap-2 rounded-2xl bg-sand-50 p-2" style={{ gridTemplateColumns: `repeat(${Math.max(1, summary.floors)}, minmax(0, 1fr))` }}>
        {plan
          ? plan.floors.map((f) => (
              <div key={f.level}>
                <PlanSvg floor={f} envelope={plan.envelope} compact className="h-44 w-full" />
                <div className="text-center text-[10px] uppercase tracking-wider text-night-900/50">{f.level === 0 ? "Ground" : `Floor ${f.level}`}</div>
              </div>
            ))
          : <div className="h-48 animate-pulse rounded-xl bg-night-900/10" style={{ gridColumn: `span ${Math.max(1, summary.floors)}` }} />}
      </div>
      <ScoreBars scores={summary.scores} compact />
      <div className="mt-auto flex items-center justify-between border-t border-white/[0.06] pt-4">
        <div>
          <div className="text-[10px] uppercase tracking-wider text-white/40">Estimated cost</div>
          <div className="font-display text-2xl text-white">{inr(summary.cost_total_inr)}</div>
        </div>
        <span className="btn-primary transition group-hover:translate-x-0.5">Walk through →</span>
      </div>
    </Link>
  );
}
