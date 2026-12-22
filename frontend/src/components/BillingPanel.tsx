"use client";

import React, { useState } from "react";
import { Check, Clipboard, Download } from "lucide-react";
import type { BillingConfig } from "@/types/contract";

interface BillingPanelProps {
  mode: "billing" | "stripe";
  config: BillingConfig | null;
  onNotify: (msg: string) => void;
}

function triggerDownload(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function BillingPanel({ mode, config, onNotify }: BillingPanelProps) {
  const [copied, setCopied] = useState(false);

  if (!config) {
    return (
      <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-8 text-center text-xs text-slate-500 dark:border-slate-700 dark:bg-slate-900/50 dark:text-slate-400">
        Click <strong className="text-slate-800 dark:text-slate-200">Approve &amp; Generate</strong> below to emit the{" "}
        {mode === "billing" ? "invoice schedule." : "Stripe/ERP-ready JSON payload."}
      </div>
    );
  }

  function handleDownloadCsv() {
    if (!config) return;
    const header = "period_index,label,amount,currency,payment_terms_days";
    const rows = config.schedule.map(
      (r) => `${r.period_index},"${r.label}",${r.amount},${r.currency},${r.payment_terms_days}`
    );
    triggerDownload(
      `${config.deal_id}-billing-schedule.csv`,
      [header, ...rows].join("\n"),
      "text/csv"
    );
    onNotify("Downloaded billing schedule CSV.");
  }

  function handleDownloadJson() {
    if (!config) return;
    triggerDownload(
      `${config.deal_id}-stripe-payload.json`,
      JSON.stringify(config.stripe_payload, null, 2),
      "application/json"
    );
    onNotify("Downloaded Stripe payload JSON.");
  }

  function handleCopyJson() {
    if (!config) return;
    void navigator.clipboard.writeText(JSON.stringify(config.stripe_payload, null, 2));
    setCopied(true);
    onNotify("Copied Stripe JSON to clipboard.");
    setTimeout(() => setCopied(false), 1800);
  }

  if (mode === "stripe") {
    return (
      <div className="space-y-3">
        <div className="flex items-center justify-end gap-2">
          <button
            onClick={handleDownloadJson}
            className="flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            <Download className="h-3.5 w-3.5" />
            Download JSON
          </button>
          <button
            onClick={handleCopyJson}
            className="flex items-center gap-1.5 rounded-md border border-slate-900 bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800 dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-white"
          >
            {copied ? <Check className="h-3.5 w-3.5" /> : <Clipboard className="h-3.5 w-3.5" />}
            {copied ? "Copied" : "Copy JSON"}
          </button>
        </div>
        <pre className="overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-[11px] leading-relaxed text-slate-800 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-200">
          {JSON.stringify(config.stripe_payload, null, 2)}
        </pre>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-slate-500 dark:text-slate-400">
          Approved by <strong className="text-slate-800 dark:text-slate-200">{config.approved_by}</strong>
        </span>
        <button
          onClick={handleDownloadCsv}
          className="flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          <Download className="h-3.5 w-3.5" />
          Download CSV
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3 text-xs">
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-900/60">
          <div className="text-slate-500 dark:text-slate-400">Customer</div>
          <div className="mt-1 font-semibold text-slate-900 dark:text-white">{config.customer_name}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-900/60">
          <div className="text-slate-500 dark:text-slate-400">Cycle / Terms</div>
          <div className="mt-1 font-semibold text-slate-900 dark:text-white">
            {config.billing_cycle} · Net {config.payment_terms_days}
          </div>
        </div>
      </div>

      <div className="overflow-hidden rounded-lg border border-slate-200 dark:border-slate-800">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 text-slate-600 dark:bg-slate-900 dark:text-slate-400">
            <tr>
              <th className="px-3 py-2 font-medium">#</th>
              <th className="px-3 py-2 font-medium">Invoice</th>
              <th className="px-3 py-2 font-medium text-right">Amount</th>
              <th className="px-3 py-2 font-medium text-right">Terms</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200 bg-white dark:divide-slate-800 dark:bg-slate-950">
            {config.schedule.map((row) => (
              <tr key={row.period_index}>
                <td className="px-3 py-2 text-slate-500 dark:text-slate-400">{row.period_index}</td>
                <td className="px-3 py-2 text-slate-800 dark:text-slate-200">{row.label}</td>
                <td className="px-3 py-2 text-right font-medium text-slate-900 dark:text-white">
                  {row.currency} {Number(row.amount).toLocaleString()}
                </td>
                <td className="px-3 py-2 text-right text-slate-600 dark:text-slate-400">
                  Net {row.payment_terms_days}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
