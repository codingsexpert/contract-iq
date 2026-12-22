"use client";

import React, { useMemo, useState } from "react";
import { AlertTriangle, Search, ShieldAlert, Table2, X } from "lucide-react";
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
  group: "Parties & Dates" | "Pricing & Revenue" | "Renewal & Terms";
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

const FIELD_STATUS_STYLE: Record<string, string> = {
  VALID: "border-slate-200 bg-slate-100 text-slate-600",
  CONFLICT: "border-amber-300 bg-amber-50 text-amber-800",
  LOW_CONFIDENCE: "border-amber-200 bg-amber-50 text-amber-700",
  MISSING: "border-rose-200 bg-rose-50 text-rose-700",
  HUMAN_OVERRIDDEN: "border-slate-300 bg-slate-200 text-slate-800",
};

type FilterMode = "ALL" | "CONFLICT" | "LOW_CONF" | "OVERRIDDEN";

export function TermsSkeleton() {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="Loading contract terms">
      {[1, 2, 3, 4, 5].map((n) => (
        <div key={n} className="animate-pulse rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="flex justify-between">
            <div className="h-3.5 w-32 rounded bg-slate-200" />
            <div className="h-3 w-20 rounded bg-slate-100" />
          </div>
          <div className="mt-3 h-4 w-44 rounded bg-slate-200" />
          <div className="mt-2 h-3 w-full rounded bg-slate-100" />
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
  const [filter, setFilter] = useState<FilterMode>("ALL");
  const [query, setQuery] = useState("");

  const counts = useMemo(
    () => ({
      ALL: termRows.length,
      CONFLICT: termRows.filter((r) => r.field.status === "CONFLICT").length,
      LOW_CONF: termRows.filter((r) => r.field.status === "LOW_CONFIDENCE").length,
      OVERRIDDEN: termRows.filter((r) => (overrides[r.field.field_name] ?? "").trim() !== "").length,
    }),
    [termRows, overrides]
  );

  const filteredRows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return termRows.filter((r) => {
      if (filter === "CONFLICT" && r.field.status !== "CONFLICT") return false;
      if (filter === "LOW_CONF" && r.field.status !== "LOW_CONFIDENCE") return false;
      if (filter === "OVERRIDDEN" && (overrides[r.field.field_name] ?? "").trim() === "") return false;
      if (!q) return true;
      return (
        r.field.field_name.toLowerCase().includes(q) ||
        String(r.field.value ?? "").toLowerCase().includes(q) ||
        (r.field.evidence?.verbatim_quote ?? "").toLowerCase().includes(q)
      );
    });
  }, [termRows, filter, query, overrides]);

  const grouped = useMemo(() => {
    const order: TermRow["group"][] = [
      "Parties & Dates",
      "Pricing & Revenue",
      "Renewal & Terms",
    ];
    return order
      .map((name) => ({ name, rows: filteredRows.filter((r) => r.group === name) }))
      .filter((g) => g.rows.length > 0);
  }, [filteredRows]);

  const allLineItems: { docId: string; item: LineItem }[] = useMemo(() => {
    const items: { docId: string; item: LineItem }[] = [];
    for (const doc of deal.documents) {
      for (const item of doc.line_items ?? []) {
        items.push({ docId: doc.source_doc_id, item });
      }
    }
    return items;
  }, [deal.documents]);

  if (loading) {
    return <TermsSkeleton />;
  }

  return (
    <div className="space-y-4">
      {/* Cross-Document Conflicts */}
      {deal.validation.conflicts.length > 0 && (
        <div className="space-y-2 rounded-xl border border-amber-200 bg-amber-50/60 p-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-900">
            <AlertTriangle className="h-4 w-4 text-amber-700" />
            Cross-Document Conflicts ({deal.validation.conflicts.length})
          </div>
          {deal.validation.conflicts.map((c, idx) => (
            <button
              key={`${c.field_name}-${idx}`}
              onClick={() => {
                const targetDoc = deal.documents.find((d) => d.source_doc_id === c.higher_doc_id);
                const fld = targetDoc?.[c.field_name as keyof typeof targetDoc] as
                  | ExtractedField
                  | undefined;
                if (fld?.evidence) onJumpToEvidence(fld.evidence, c.field_name);
              }}
              className="w-full rounded-lg border border-amber-200 bg-white p-2.5 text-left text-xs transition hover:border-amber-400"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono font-semibold text-slate-900">{c.field_name}</span>
                <span className="text-[11px] font-medium text-amber-800">
                  Recommended: {String(c.recommended_value)}
                </span>
              </div>
              <p className="mt-1 text-[11px] text-slate-600">{c.note}</p>
            </button>
          ))}
        </div>
      )}

      {/* Deterministic Validation Issues */}
      {deal.validation.issues.length > 0 && (
        <div className="space-y-1.5 rounded-xl border border-rose-200 bg-rose-50/60 p-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-rose-900">
            <ShieldAlert className="h-4 w-4 text-rose-700" />
            Validation Issues ({deal.validation.issues.length})
          </div>
          {deal.validation.issues.map((issue, idx) => (
            <div
              key={`${issue.rule}-${idx}`}
              className="rounded-lg border border-rose-200 bg-white p-2 text-[11px] text-slate-700"
            >
              <span className="font-mono font-semibold text-rose-700">[{issue.severity}]</span>{" "}
              {issue.message}
            </div>
          ))}
        </div>
      )}

      {/* Filter Pills + Quick Search */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1">
          {(
            [
              ["ALL", "All"],
              ["CONFLICT", "Conflicts"],
              ["LOW_CONF", "Low Conf"],
              ["OVERRIDDEN", "Overridden"],
            ] as [FilterMode, string][]
          ).map(([mode, label]) => {
            const active = filter === mode;
            return (
              <button
                key={mode}
                onClick={() => setFilter(mode)}
                aria-pressed={active}
                className={`rounded-md border px-2 py-1 text-[11px] font-medium transition ${
                  active
                    ? "border-slate-900 bg-slate-900 text-white"
                    : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                }`}
              >
                {label} <span className="opacity-70">{counts[mode]}</span>
              </button>
            );
          })}
        </div>

        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter terms..."
            aria-label="Filter terms"
            className="w-40 rounded-md border border-slate-200 bg-white py-1 pl-7 pr-6 text-xs text-slate-800 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
          />
          {query && (
            <button
              onClick={() => setQuery("")}
              className="absolute right-1.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700"
              aria-label="Clear search"
            >
              <X className="h-3 w-3" />
            </button>
          )}
        </div>
      </div>

      {/* Grouped Term Cards */}
      {grouped.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-6 text-center text-xs text-slate-500">
          No fields match the active filter.
        </div>
      ) : (
        grouped.map((group) => (
          <div key={group.name} className="space-y-2">
            <h2 className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              {group.name}
            </h2>
            {group.rows.map((row, idx) => {
              const f = row.field;
              const displayVal = f.value === null ? "—" : String(f.value);
              const pendingOverride = overrides[f.field_name] ?? "";
              const hasOverride = pendingOverride.trim() !== "";
              const isSelected =
                highlight?.source_doc_id === row.docId &&
                highlight?.verbatim_quote === f.evidence?.verbatim_quote;
              return (
                <div
                  key={`${row.docId}-${f.field_name}-${idx}`}
                  role="button"
                  tabIndex={0}
                  onClick={() => onJumpToEvidence(f.evidence, f.field_name)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onJumpToEvidence(f.evidence, f.field_name);
                    }
                  }}
                  className={`cursor-pointer rounded-lg border p-3 transition focus:outline-none focus:ring-2 focus:ring-slate-900/20 ${
                    isSelected
                      ? "border-slate-900 bg-slate-50 shadow-sm"
                      : "border-slate-200 bg-white hover:border-slate-300"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <span className="font-mono text-xs font-medium text-slate-900">
                        {f.field_name}
                      </span>
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${
                          hasOverride
                            ? FIELD_STATUS_STYLE.HUMAN_OVERRIDDEN
                            : FIELD_STATUS_STYLE[f.status] ?? FIELD_STATUS_STYLE.VALID
                        }`}
                      >
                        {hasOverride ? "PENDING OVERRIDE" : f.status.replace("_", " ")}
                      </span>
                    </div>
                    <span className="font-mono text-[10px] text-slate-500">
                      {row.docType.replace("_", " ")} · p.{f.evidence?.page_number ?? "?"} ·{" "}
                      {f.evidence ? `${Math.round(f.evidence.confidence * 100)}%` : "—"}
                    </span>
                  </div>

                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className={`text-sm font-semibold ${
                          hasOverride ? "text-slate-400 line-through" : "text-slate-900"
                        }`}
                      >
                        {displayVal}
                      </span>
                      {hasOverride && (
                        <span className="text-sm font-semibold text-slate-900">
                          → {pendingOverride}
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="text"
                        placeholder="Override..."
                        value={pendingOverride}
                        onChange={(e) => onOverrideChange(f.field_name, e.target.value)}
                        aria-label={`Override ${f.field_name}`}
                        className="w-36 rounded-md border border-slate-300 bg-white px-2 py-1 text-xs text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
                      />
                      {hasOverride && (
                        <button
                          onClick={() => onOverrideChange(f.field_name, "")}
                          className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                          title="Reset override"
                          aria-label={`Reset override for ${f.field_name}`}
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  {f.evidence?.verbatim_quote && (
                    <p className="mt-1.5 truncate text-[11px] text-slate-500">
                      &ldquo;{f.evidence.verbatim_quote}&rdquo;
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        ))
      )}

      {/* Extracted Line Items Table */}
      {allLineItems.length > 0 && (
        <div className="space-y-2 pt-1">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            <Table2 className="h-3.5 w-3.5" />
            Extracted Line Items ({allLineItems.length})
          </div>
          <div className="overflow-hidden rounded-lg border border-slate-200">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-500">
                <tr>
                  <th className="px-3 py-2 font-medium">Description</th>
                  <th className="px-3 py-2 font-medium text-right">Qty</th>
                  <th className="px-3 py-2 font-medium text-right">Unit Price</th>
                  <th className="px-3 py-2 font-medium text-right">Annual</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 bg-white">
                {allLineItems.map(({ docId, item }, i) => (
                  <tr
                    key={`${docId}-${item.description}-${i}`}
                    onClick={() => onJumpToEvidence(item.evidence, item.description)}
                    className={`transition ${
                      item.evidence ? "cursor-pointer hover:bg-slate-50" : ""
                    }`}
                  >
                    <td className="px-3 py-2 text-slate-800">{item.description}</td>
                    <td className="px-3 py-2 text-right font-mono text-slate-600">
                      {item.quantity ?? "—"}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-slate-600">
                      {item.unit_price !== null ? `$${Number(item.unit_price).toLocaleString()}` : "—"}
                    </td>
                    <td className="px-3 py-2 text-right font-mono font-medium text-slate-900">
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
