"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { PlotT, Project } from "@/lib/types";
import { ErrorNote, Page, useAuth } from "@/components/ui";
import { PlotDiagram } from "@/components/RequirementsEditor";
import { FACING_NAME, FT } from "@/lib/units";

export default function Projects() {
  const ready = useAuth();
  const [items, setItems] = useState<Project[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (ready) api<Project[]>("/projects").then(setItems).catch((e) => setErr(e.message));
  }, [ready]);
  const create = async () => {
    const p = await api("/projects", { method: "POST", json: { title: `House ${(items?.length || 0) + 1}` } });
    location.href = `/projects/${p.id}`;
  };
  const remove = async (e: React.MouseEvent, id: number) => {
    e.preventDefault();
    if (!confirm("Delete this project and all its plans? This cannot be undone.")) return;
    await api(`/projects/${id}`, { method: "DELETE" });
    setItems((it) => it?.filter((p) => p.id !== id) || null);
  };
  return (
    <Page>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="eyebrow">Your studio</div>
          <h1 className="mt-1">My homes</h1>
        </div>
        <button className="btn-primary btn-lg" onClick={create}>+ New home</button>
      </div>
      <div className="mt-6"><ErrorNote msg={err} /></div>
      {!items && !err && <div className="mt-8 grid gap-5 md:grid-cols-2 lg:grid-cols-3">{[0, 1, 2].map((i) => <div key={i} className="skeleton h-72" />)}</div>}
      {items && items.length === 0 && (
        <div className="card mt-8 flex flex-col items-center gap-4 py-16 text-center">
          <div className="font-display text-3xl text-white">Nothing here yet</div>
          <p className="max-w-sm text-sm text-white/50">Start with a sentence about your plot and the home you want. You&apos;ll have options to walk through in about a minute.</p>
          <button className="btn-primary" onClick={create}>Design my first home</button>
        </div>
      )}
      <div className="mt-8 grid gap-5 md:grid-cols-2 lg:grid-cols-3">
        {items?.map((p) => (
          <Link key={p.id} href={`/projects/${p.id}`} className="card group flex flex-col gap-4 p-5 transition hover:-translate-y-1 hover:border-ember-400/40">
            <div className="flex h-44 items-center justify-center rounded-2xl border border-white/[0.06] bg-night-950/50 p-3">
              {p.plot?.width_mm ? (
                <PlotDiagram plot={{ width_mm: p.plot.width_mm, depth_mm: p.plot.depth_mm || p.plot.width_mm, facing: p.plot.facing || "E", road_width_mm: p.plot.road_width_mm || 9000, corner: !!p.plot.corner } as PlotT} className="h-full" />
              ) : <span className="text-sm text-white/30">Plot not set yet</span>}
            </div>
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate font-display text-2xl text-white">{p.title}</div>
                <div className="text-sm text-white/45">
                  {p.plot?.width_mm ? `${Math.round(p.plot.width_mm / FT)}×${Math.round((p.plot.depth_mm || 0) / FT)} ft · ${FACING_NAME[p.plot.facing || "E"]}-facing` : "Plot not set"}
                </div>
              </div>
              <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs ${p.plans ? "bg-ember-400/15 text-ember-300" : "bg-white/5 text-white/40"}`}>
                {p.plans} plan{p.plans === 1 ? "" : "s"}
              </span>
            </div>
            {p.brief_text && <p className="line-clamp-2 text-sm text-white/50">“{p.brief_text}”</p>}
            <div className="mt-auto flex items-center justify-between border-t border-white/[0.06] pt-3 text-sm">
              <span className="text-white/60 transition group-hover:text-ember-300">Open →</span>
              <button className="text-xs text-white/30 transition hover:text-red-300" onClick={(e) => remove(e, p.id)}>Delete</button>
            </div>
          </Link>
        ))}
      </div>
    </Page>
  );
}
