"use client";

import React from "react";
import { CheckCircle2, RotateCcw, XCircle } from "lucide-react";

interface ApprovalBarProps {
  reviewer: string;
  status: string;
  loading: boolean;
  overrideCount: number;
  onReviewerChange: (value: string) => void;
  onClearOverrides: () => void;
  onDecision: (action: "APPROVE" | "REJECT") => void;
}

export function ApprovalBar({
  reviewer,
  status,
  loading,
  overrideCount,
  onReviewerChange,
  onClearOverrides,
  onDecision,
}: ApprovalBarProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 bg-slate-50 px-4 py-3 dark:border-slate-800 dark:bg-slate-900/80">
      <div className="flex items-center gap-2">
        <input
          type="text"
          value={reviewer}
          onChange={(e) => onReviewerChange(e.target.value)}
          placeholder="Reviewer email"
          aria-label="Reviewer email"
          className="w-44 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-slate-900 focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100 dark:focus:border-slate-400"
        />
        {overrideCount > 0 && (
          <button
            onClick={onClearOverrides}
            className="flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
            title="Clear all pending overrides"
          >
            <RotateCcw className="h-3 w-3" />
            Clear {overrideCount}
          </button>
        )}
      </div>

      <div className="flex items-center gap-2">
        <button
          onClick={() => onDecision("REJECT")}
          disabled={loading}
          className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-100 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          <XCircle className="h-3.5 w-3.5" />
          Reject
        </button>
        <button
          onClick={() => onDecision("APPROVE")}
          disabled={loading}
          className="flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-slate-800 disabled:opacity-50 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-white"
        >
          <CheckCircle2 className="h-3.5 w-3.5" />
          {status === "APPROVED" ? "Re-Approve" : "Approve & Generate"}
        </button>
      </div>
    </div>
  );
}
