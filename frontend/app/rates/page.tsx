"use client";
import { useEffect, useState } from "react";
import { api, getToken } from "@/lib/api";
import { ErrorNote, Page } from "@/components/ui";

type Rates = { as_of: string; items: Record<string, { unit: string; label: string; basic: number; standard: number; premium: number }> };

export default function RatesPage() {
  const [rates, setRates] = useState<Rates | null>(null);
  const [edits, setEdits] = useState<Record<string, number>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api<Rates>("/rates", { auth: false }).then(setRates).catch((e) => setErr(e.message));
  }, []);
  const save = async () => {
    const body = Object.entries(edits).map(([k, v]) => {
      const [item, finish_level] = k.split("|");
      return { item, finish_level, rate_inr: v };
    });
    try {
      setRates(await api<Rates>("/rates", { method: "PUT", json: body }));
      setEdits({});
      setMsg("Saved. New estimates use these rates.");
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const changed = Object.keys(edits).length;
  return (
    <Page>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="eyebrow">Cost settings</div>
          <h1 className="mt-1">Construction rates</h1>
          <p className="mt-2 max-w-xl text-sm text-white/50">
            Used for every cost estimate. The defaults are illustrative Bengaluru figures{rates ? ` (as of ${rates.as_of})` : ""}. Replace them with quotes from local builders.
          </p>
        </div>
        <button className="btn-primary" onClick={save} disabled={!changed || !getToken()}>{changed ? `Save ${changed} change${changed === 1 ? "" : "s"}` : "Save changes"}</button>
      </div>
      <div className="mt-6 space-y-3">
        <ErrorNote msg={err} />
        {msg && <div className="rounded-2xl border border-emerald-400/20 bg-emerald-400/[0.07] p-3.5 text-sm text-emerald-200">{msg}</div>}
      </div>
      {!rates ? <div className="skeleton mt-6 h-96" /> : (
        <div className="card mt-6 overflow-x-auto p-0">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-white/[0.03] text-left text-[11px] uppercase tracking-wider text-white/40">
                <th className="px-5 py-3 font-medium">Item</th><th className="font-medium">Unit</th>
                <th className="font-medium">Basic ₹</th><th className="font-medium">Standard ₹</th><th className="font-medium">Premium ₹</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(rates.items).map(([item, r]) => (
                <tr key={item} className="border-t border-white/[0.05] transition hover:bg-white/[0.02]">
                  <td className="px-5 py-2.5 text-white/85">{r.label}</td>
                  <td className="text-white/45">{r.unit}</td>
                  {(["basic", "standard", "premium"] as const).map((lvl) => (
                    <td key={lvl} className="pr-3">
                      <input type="number" defaultValue={r[lvl]}
                        className={`w-28 rounded-lg border bg-white/[0.04] px-2 py-1.5 tabular-nums text-white outline-none transition focus:border-ember-400/60 ${edits[`${item}|${lvl}`] !== undefined ? "border-ember-400/50" : "border-white/10"}`}
                        onChange={(e) => setEdits((x) => ({ ...x, [`${item}|${lvl}`]: +e.target.value }))} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Page>
  );
}
