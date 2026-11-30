"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Cost } from "@/lib/types";
import { inr, inrFull } from "@/lib/units";

interface Props {
  planId: string;
  initial: Cost;
  onBudgetOption?: (action: string, value: unknown) => void;
  readOnly?: boolean;
}

const MAT_LABELS: Record<string, string> = {
  bricks_nos: "Bricks (nos)", cement_bags: "Cement (50 kg bags)", sand_m3: "Sand (m³)", aggregate_m3: "Aggregate (m³)", steel_kg: "Steel (kg)",
};

export default function CostPanel({ planId, initial, onBudgetOption, readOnly }: Props) {
  const [finish, setFinish] = useState(initial.finish_level);
  const [cost, setCost] = useState<Cost>(initial);
  const [open, setOpen] = useState(false);

  useEffect(() => { setCost(initial); }, [initial]);
  useEffect(() => {
    if (readOnly || finish === initial.finish_level) {
      setCost(initial);
      return;
    }
    api<Cost>(`/plans/${planId}/cost?finish=${finish}`).then(setCost).catch(() => undefined);
  }, [finish, planId, initial, readOnly]);

  const b = cost.budget;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="label">Estimated construction cost</div>
          <div className="font-display text-5xl tabular-nums text-white">{inr(cost.total_inr)}</div>
          <div className="text-sm text-ink-500">
            about {inrFull(cost.per_sqft_inr)} / sq ft · {Math.round(cost.builtup_m2 * 10.764)} sq ft built-up
          </div>
        </div>
        {!readOnly && (
          <div className="flex gap-1">
            {(["basic", "standard", "premium"] as const).map((f) => (
              <button key={f} className={finish === f ? "chip-on" : "chip"} onClick={() => setFinish(f)}>{f}</button>
            ))}
          </div>
        )}
      </div>

      {b.status !== "no_budget" && (
        <div className={`rounded-2xl p-4 text-sm ${b.status === "within" ? "border border-emerald-400/20 bg-emerald-400/[0.07] text-emerald-200" : "border border-amber-400/20 bg-amber-400/[0.07] text-amber-100"}`}>
          <div className="font-medium">{b.message}</div>
          {b.status === "over" && b.suggestions && (
            <ul className="mt-2 space-y-1">
              {b.suggestions.map((s, i) => (
                <li key={i} className="flex items-center justify-between gap-2">
                  <span>{s.message}{s.fits ? " (fits)" : ""}</span>
                  {onBudgetOption && !readOnly && (
                    <button className="chip" onClick={() => onBudgetOption(s.action, s.value)}>Apply</button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="grid grid-cols-2 gap-2">
        {Object.entries(cost.materials).map(([k, v]) => (
          <div key={k} className="rounded-xl border border-white/[0.06] bg-white/[0.03] px-3 py-2">
            <div className="text-[11px] text-ink-500">{MAT_LABELS[k] || k}</div>
            <div className="font-medium tabular-nums">{v.toLocaleString("en-IN")}</div>
          </div>
        ))}
      </div>

      <button className="text-sm text-ember-300 transition hover:text-ember-400" onClick={() => setOpen((o) => !o)}>
        {open ? "Hide" : "Show"} bill of quantities
      </button>
      {open && (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-ink-500">
              <th className="py-1">Item</th><th>Qty</th><th>Rate</th><th className="text-right">Amount</th>
            </tr>
          </thead>
          <tbody>
            {cost.items.map((it) => (
              <tr key={it.item} className="border-t border-white/[0.06]">
                <td className="py-1.5">{it.label}</td>
                <td className="tabular-nums">{it.qty.toLocaleString("en-IN")} {it.unit}</td>
                <td className="tabular-nums">{inrFull(it.rate_inr)}</td>
                <td className="text-right tabular-nums">{inrFull(it.amount_inr)}</td>
              </tr>
            ))}
            <tr className="border-t border-white/[0.06] text-ink-500">
              <td className="py-1.5" colSpan={3}>Contingency</td>
              <td className="text-right tabular-nums">{inrFull(cost.contingency_inr)}</td>
            </tr>
            <tr className="border-t border-white/20 font-semibold text-white">
              <td className="py-1.5" colSpan={3}>Total</td>
              <td className="text-right tabular-nums">{inrFull(cost.total_inr)}</td>
            </tr>
          </tbody>
        </table>
      )}
      <p className="text-xs text-ink-500">{cost.disclaimer} Rates as of {cost.rates_as_of}.</p>
    </div>
  );
}
