"use client";
import dynamic from "next/dynamic";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, download } from "@/lib/api";
import type { Plan, Requirements } from "@/lib/types";
import { floorName, inr, sqft } from "@/lib/units";
import PlanSvg from "@/components/PlanSvg";
import CostPanel from "@/components/CostPanel";
import { Disclaimer, ErrorNote, ScoreBars, ScoreRing } from "@/components/ui";

const HouseViewer = dynamic(() => import("@/components/HouseViewer"), {
  ssr: false,
  loading: () => <div className="skeleton h-full w-full" />,
});

export default function SharedPlan() {
  const { token } = useParams<{ token: string }>();
  const [data, setData] = useState<{ plan: Plan; requirements: Requirements; project_title: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [level, setLevel] = useState(0);
  const [view, setView] = useState<"2d" | "3d">("3d");
  useEffect(() => {
    api(`/share/${token}`, { auth: false }).then(setData).catch((e) => setErr(e.message));
  }, [token]);
  if (err) return <div className="mx-auto max-w-3xl px-5 py-16"><ErrorNote msg={err} /></div>;
  if (!data) return <div className="mx-auto max-w-[1400px] space-y-4 px-5 py-8"><div className="skeleton h-12 w-80" /><div className="skeleton h-[70vh]" /></div>;
  const { plan, requirements: req } = data;
  return (
    <div className="mx-auto max-w-[1400px] space-y-5 px-5 py-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-center gap-4">
          <ScoreRing value={plan.scores.overall} size={64} label="score" />
          <div>
            <div className="eyebrow">Shared house plan · view only</div>
            <h1 className="text-4xl">{data.project_title}</h1>
            <div className="mt-1 text-sm text-white/50">{req.bhk} BHK · {sqft(plan.cost.builtup_m2)} ft² · {inr(plan.cost.total_inr)}</div>
          </div>
        </div>
        <div className="flex gap-2">
          <button className="btn-ghost" onClick={() => download(`/share/${token}/export?format=pdf`, "house-plan.pdf", false)}>PDF</button>
          <button className="btn-ghost" onClick={() => download(`/share/${token}/export?format=dxf`, "house-plan.dxf", false)}>DXF</button>
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <div className="seg">
          <button className={view === "3d" ? "seg-on" : ""} onClick={() => setView("3d")}>3D house</button>
          <button className={view === "2d" ? "seg-on" : ""} onClick={() => setView("2d")}>2D plan</button>
        </div>
        {view === "2d" && plan.floors.length > 1 && (
          <div className="seg">
            {plan.floors.map((f) => <button key={f.level} className={level === f.level ? "seg-on" : ""} onClick={() => setLevel(f.level)}>{floorName(f.level)}</button>)}
          </div>
        )}
      </div>
      {view === "3d" ? (
        <HouseViewer plan={plan} className="h-[74vh] min-h-[520px] rounded-3xl border border-white/[0.07]" />
      ) : (
        <div className="paper p-3"><PlanSvg floor={plan.floors[level]} envelope={plan.envelope} className="h-[70vh] w-full" /></div>
      )}
      <div className="grid gap-5 md:grid-cols-2">
        <div className="card p-6"><div className="label">Scores</div><ScoreBars scores={plan.scores} /></div>
        <div className="card p-6"><CostPanel planId="" initial={plan.cost} readOnly /></div>
      </div>
      <div className="pt-6"><Disclaimer /></div>
    </div>
  );
}
