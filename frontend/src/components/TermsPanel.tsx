"use client";

import React, { useMemo, useState } from "react";
import { AlertTriangle, Check, Pencil, ShieldAlert, Table2, X } from "lucide-react";
import type {
  ClauseEvidence,
  DealAnalysisResponse,
  ExtractedField,
  LineItem,
} from "@/types/contract";

export interface TermRow {
  docId: string;
  docType: string;
  field: ExtractedField;
  group: "Parties & Dates" | "Pricing & Payment" | "Renewal";
}

interface TermsPanelProps {
  deal: DealAnalysisResponse;
  termRows: TermRow[];
  loading: boolean;
  highlight: ClauseEvidence | null;
  overrides: Record<string, string>;
  onOverrideChange: (fieldName: string, value: string) => void;
  onJumpToEvidence: (ev: ClauseEvidence | null | undefined, label?: string) => void;
}

const FRIENDLY_LABELS: Record<string, string> = {
  vendor_name: "Vendor",
  customer_name: "Customer",
  effective_date: "Start Date",
  end_date: "End Date",
  term_months: "Contract Length",
  currency: "Currency",
  billing_cycle: "Billing Cycle",
  payment_terms_days: "Payment Terms",
  late_fee_percent: "Late Fee",
  total_contract_value: "Total Contract Value",
  annual_recurring_revenue: "Annual Revenue (ARR)",
  minimum_annual_commitment: "Minimum Annual Commitment",
  auto_renew: "Auto-Renewal",
  renewal_notice_days: "Renewal Notice",
};

function formatDisplayValue(fieldName: string, raw: unknown): string {
  if (raw === null || raw === undefined || raw === "") return "—";
  if (fieldName === "payment_terms_days") return `Net ${raw} days`;
  if (fieldName === "term_months") return `${raw} months`;
  if (fieldName === "renewal_notice_days") return `${raw} days notice`;
  if (fieldName === "late_fee_percent") return `${raw}% / month`;
  if (fieldName === "auto_renew") return raw === true || raw === "true" ? "Yes" : "No";
  if (
    fieldName === "total_contract_value" ||
    fieldName === "annual_recurring_revenue" ||
    fieldName === "minimum_annual_commitment"
  ) {
    const n = Number(raw);
    return Number.isNaN(n) ? String(raw) : `$${n.toLocaleString()}`;
  }
  if (fieldName === "billing_cycle") {
    return String(raw)
      .toLowerCase()
      .replace(/_/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  }
  return String(raw);
}

export function TermsSkeleton() {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="Loading contract terms">
      {[1, 2, 3, 4].map((n) => (
        <div
          key={n}
          className="animate-pulse rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="h-3.5 w-28 rounded bg-slate-200 dark:bg-slate-800" />
          <div className="mt-2.5 h-4 w-44 rounded bg-slate-100 dark:bg-slate-800/70" />
        </div>
      ))}
    </div>
  );
}

export function TermsPanel({
  deal,
  termRows,
  loading,
  highlight,
  overrides,
  onOverrideChange,
  onJumpToEvidence,
}: TermsPanelProps) {
  const [editingField, setEditingField] = useState<string | null>(null);
  const [onlyFlagged, setOnlyFlagged] = useState(false);

  const visibleRows = useMemo(
    () =>
      onlyFlagged
        ? termRows.filter(
            (r) =>
              r.field.status === "CONFLICT" ||
              r.field.status === "LOW_CONFIDENCE" ||
              (overrides[r.field.field_name] ?? "").trim() !== ""
          )
        : termRows,
    [termRows, onlyFlagged, overrides]
  );

  const grouped = useMemo(() => {
    const order: TermRow["group"][] = ["Parties & Dates", "Pricing & Payment", "Renewal"];
    return order
      .map((name) => ({ name, rows: visibleRows.filter((r) => r.group === name) }))
      .filter((g) => g.rows.length > 0);
  }, [visibleRows]);

  const flaggedCount = useMemo(
    () =>
      termRows.filter(
        (r) => r.field.status === "CONFLICT" || r.field.status === "LOW_CONFIDENCE"
      ).length,
    [termRows]
  );

  const allLineItems: { docId: string; item: LineItem }[] = useMemo(() => {
    const items: { docId: string; item: LineItem }[] = [];
    for (const doc of deal.documents) {
      for (const item of doc.line_items ?? []) {
        items.push({ docId: doc.source_doc_id, item });
      }
    }
    return items;
  }, [deal.documents]);

  if (loading) return <TermsSkeleton />;

  return (
    <div className="space-y-4">
      {deal.validation.conflicts.length > 0 && (
        <div className="space-y-2 rounded-xl border border-amber-200 bg-amber-50/70 p-3.5 dark:border-amber-500/30 dark:bg-amber-500/10">
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-900 dark:text-amber-200">
            <AlertTriangle className="h-4 w-4 text-amber-700 dark:text-amber-400" />
            {deal.validation.conflicts.length} conflicting term
            {deal.validation.conflicts.length > 1 ? "s" : ""} found — click to check in PDF
          </div>
          {deal.validation.conflicts.map((c, idx) => (
            <button
              key={`${c.field_name}-${idx}`}
              onClick={() => {
                const targetDoc = deal.documents.find((d) => d.source_doc_id === c.higher_doc_id);
                const fld = targetDoc?.[c.field_name as keyof typeof targetDoc] as
                  | ExtractedField
                  | undefined;
                if (fld?.evidence) {
                  onJumpToEvidence(fld.evidence, FRIENDLY_LABELS[c.field_name] ?? c.field_name);
                }
              }}
              className="w-full rounded-lg border border-amber-200 bg-white px-3 py-2 text-left text-xs transition hover:border-amber-400 dark:border-amber-500/25 dark:bg-slate-900/90 dark:hover:border-amber-400/60"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-slate-900 dark:text-slate-100">
                  {FRIENDLY_LABELS[c.field_name] ?? c.field_name}
                </span>
                <span className="text-[11px] font-medium text-amber-800 dark:text-amber-300">
                  Suggested: {formatDisplayValue(c.field_name, c.recommended_value)}
                </span>
              </div>
              <p className="mt-0.5 text-[11px] text-slate-600 dark:text-slate-400">{c.note}</p>
            </button>
          ))}
        </div>
      )}

      {deal.validation.issues.length > 0 && (
        <div className="space-y-1.5 rounded-xl border border-rose-200 bg-rose-50/70 p-3.5 dark:border-rose-500/30 dark:bg-rose-500/10">
          <div className="flex items-center gap-2 text-xs font-semibold text-rose-900 dark:text-rose-200">
            <ShieldAlert className="h-4 w-4 text-rose-700 dark:text-rose-400" />
            Please check {deal.validation.issues.length} billing issue
            {deal.validation.issues.length > 1 ? "s" : ""}
          </div>
          {deal.validation.issues.map((issue, idx) => (
            <div
              key={`${issue.rule}-${idx}`}
              className="rounded-lg border border-rose-200 bg-white px-3 py-2 text-xs text-slate-700 dark:border-rose-500/25 dark:bg-slate-900/90 dark:text-slate-300"
            >
              {issue.message}
            </div>
          ))}
        </div>
      )}

      {flaggedCount > 0 && (
        <div className="flex items-center justify-between">
          <span className="text-xs text-slate-500 dark:text-slate-400">
            Click any item to highlight it in the contract.
          </span>
          <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 p-0.5 dark:border-slate-700 dark:bg-slate-900">
            <button
              onClick={() => setOnlyFlagged(false)}
              className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition ${
                !onlyFlagged
                  ? "bg-white text-slate-900 shadow-sm dark:bg-slate-800 dark:text-white"
                  : "text-slate-500 dark:text-slate-400"
              }`}
            >
              All ({termRows.length})
            </button>
            <button
              onClick={() => setOnlyFlagged(true)}
              className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition ${
                onlyFlagged
                  ? "bg-white text-slate-900 shadow-sm dark:bg-slate-800 dark:text-white"
                  : "text-slate-500 dark:text-slate-400"
              }`}
            >
              Needs review ({flaggedCount})
            </button>
          </div>
        </div>
      )}

      {grouped.map((group) => (
        <div key={group.name} className="space-y-1.5">
          <h2 className="px-0.5 text-[11px] font-semibold uppercase tracking-wide text-slate-400 dark:text-slate-500">
            {group.name}
          </h2>
          <div className="divide-y divide-slate-100 overflow-hidden rounded-xl border border-slate-200 bg-white dark:divide-slate-800 dark:border-slate-800 dark:bg-slate-950">
            {group.rows.map((row, idx) => {
              const f = row.field;
              const label = FRIENDLY_LABELS[f.field_name] ?? f.field_name;
              const pendingOverride = overrides[f.field_name] ?? "";
              const hasOverride = pendingOverride.trim() !== "";
              const isEditing = editingField === `${row.docId}-${f.field_name}`;
              const isSelected =
                highlight?.source_doc_id === row.docId &&
                highlight?.verbatim_quote === f.evidence?.verbatim_quote;
              const isFlagged = f.status === "CONFLICT" || f.status === "LOW_CONFIDENCE";

              return (
                <div
                  key={`${row.docId}-${f.field_name}-${idx}`}
                  role="button"
                  tabIndex={0}
                  onClick={() => onJumpToEvidence(f.evidence, label)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onJumpToEvidence(f.evidence, label);
                    }
                  }}
                  className={`cursor-pointer px-4 py-3 transition focus:outline-none ${
                    isSelected
                      ? "bg-amber-50/60 dark:bg-amber-500/10"
                      : "hover:bg-slate-50 dark:hover:bg-slate-900/70"
                  }`}
                >
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
                          {label}
                        </span>
                        {hasOverride ? (
                          <span className="rounded-full bg-slate-900 px-2 py-0.5 text-[10px] font-medium text-white dark:bg-slate-100 dark:text-slate-900">
                            Edited
                          </span>
                        ) : isFlagged ? (
                          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-medium text-amber-800 dark:bg-amber-500/20 dark:text-amber-200">
                            {f.status === "CONFLICT" ? "Conflict" : "Verify"}
                          </span>
                        ) : null}
                      </div>

                      <div className="mt-0.5 flex flex-wrap items-center gap-2">
                        <span
                          className={`text-sm font-semibold ${
                            hasOverride
                              ? "text-slate-400 line-through dark:text-slate-500"
                              : "text-slate-900 dark:text-slate-100"
                          }`}
                        >
                          {formatDisplayValue(f.field_name, f.value)}
                        </span>
                        {hasOverride && (
                          <span className="text-sm font-semibold text-slate-900 dark:text-white">
                            → {pendingOverride}
                          </span>
                        )}
                      </div>
                    </div>

                    <div
                      className="flex shrink-0 items-center gap-2"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <span className="hidden text-[11px] text-slate-400 sm:inline dark:text-slate-500">
                        {row.docType.replace("_", " ")} · p.{f.evidence?.page_number ?? "?"}
                      </span>
                      <button
                        onClick={() =>
                          setEditingField(isEditing ? null : `${row.docId}-${f.field_name}`)
                        }
                        className="flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:border-slate-600 dark:hover:text-white"
                      >
                        <Pencil className="h-3 w-3" />
                        {hasOverride ? "Change" : "Edit"}
                      </button>
                    </div>
                  </div>

                  {isEditing && (
                    <div
                      className="mt-2.5 flex items-center gap-2"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <input
                        type="text"
                        autoFocus
                        placeholder={`New value for ${label}...`}
                        value={pendingOverride}
                        onChange={(e) => onOverrideChange(f.field_name, e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === "Escape") setEditingField(null);
                        }}
                        className="flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-slate-900 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 dark:focus:border-slate-400"
                      />
                      {hasOverride && (
                        <button
                          onClick={() => {
                            onOverrideChange(f.field_name, "");
                            setEditingField(null);
                          }}
                          className="rounded-lg border border-slate-200 px-2 py-1.5 text-xs text-slate-600 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                          title="Reset"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      )}
                      <button
                        onClick={() => setEditingField(null)}
                        className="rounded-lg bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-slate-800 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-white"
                      >
                        <Check className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      ))}

      {allLineItems.length > 0 && (
        <div className="space-y-1.5">
          <div className="flex items-center gap-1.5 px-0.5 text-[11px] font-semibold uppercase tracking-wide text-slate-400 dark:text-slate-500">
            <Table2 className="h-3.5 w-3.5" />
            Pricing Items
          </div>
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-950">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-500 dark:bg-slate-900 dark:text-slate-400">
                <tr>
                  <th className="px-3.5 py-2 font-medium">Item</th>
                  <th className="px-3 py-2 text-right font-medium">Qty</th>
                  <th className="px-3 py-2 text-right font-medium">Annual</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {allLineItems.map(({ docId, item }, i) => (
                  <tr
                    key={`${docId}-${item.description}-${i}`}
                    onClick={() => onJumpToEvidence(item.evidence, item.description)}
                    className={
                      item.evidence
                        ? "cursor-pointer hover:bg-amber-50/50 dark:hover:bg-amber-500/10"
                        : ""
                    }
                  >
                    <td className="px-3.5 py-2.5 text-slate-800 dark:text-slate-200">
                      {item.description}
                    </td>
                    <td className="px-3 py-2.5 text-right text-slate-500 dark:text-slate-400">
                      {item.quantity ?? "—"}
                    </td>
                    <td className="px-3 py-2.5 text-right font-semibold text-slate-900 dark:text-white">
                      {item.annual_amount !== null
                        ? `$${Number(item.annual_amount).toLocaleString()}`
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
