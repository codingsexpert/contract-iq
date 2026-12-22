"use client";

import React from "react";
import type { AuditEntry } from "@/types/contract";

interface AuditPanelProps {
  logs: AuditEntry[];
}

export function AuditPanel({ logs }: AuditPanelProps) {
  if (logs.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-8 text-center text-xs text-slate-500 dark:border-slate-700 dark:bg-slate-900/50 dark:text-slate-400">
        No audit entries recorded yet.
      </div>
    );
  }

  return (
    <ol className="relative ml-2 space-y-3 border-l border-slate-200 pl-4 dark:border-slate-700">
      {logs.map((log, i) => (
        <li key={`${log.created_at}-${i}`} className="relative">
          <span className="absolute -left-[21px] top-2 h-2.5 w-2.5 rounded-full border-2 border-white bg-slate-900 dark:border-slate-950 dark:bg-slate-200" />
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs dark:border-slate-800 dark:bg-slate-900/60">
            <div className="flex items-center justify-between gap-2">
              <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[10px] font-semibold text-slate-800 dark:bg-slate-800 dark:text-slate-200">
                {log.action}
              </span>
              <span className="text-[10px] text-slate-500 dark:text-slate-400">
                {new Date(log.created_at).toLocaleTimeString()}
              </span>
            </div>
            <p className="mt-1.5 text-slate-700 dark:text-slate-300">
              <strong className="font-medium text-slate-900 dark:text-white">{log.actor}</strong>
              {log.field_name ? (
                <>
                  {" "}
                  updated <code className="text-slate-900 dark:text-white">{log.field_name}</code>:{" "}
                  <span className="text-slate-500 dark:text-slate-400">{String(log.old_value)}</span> →{" "}
                  <span className="font-medium text-slate-900 dark:text-white">{String(log.new_value)}</span>
                </>
              ) : log.note ? (
                <> — {log.note}</>
              ) : null}
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}
