"use client";

import React, { useRef } from "react";
import { FileSearch, Keyboard, Upload } from "lucide-react";
import type { SampleDealMeta } from "@/types/contract";

interface DealHeaderProps {
  samples: SampleDealMeta[];
  activeDealId: string;
  isSampleDeal: boolean;
  loading: boolean;
  onSelectSample: (dealId: string) => void;
  onUploadFiles: (files: FileList) => void;
}

export function DealHeader({
  samples,
  activeDealId,
  isSampleDeal,
  loading,
  onSelectSample,
  onUploadFiles,
}: DealHeaderProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  return (
    <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur">
      {/* Primary Brand & Action Bar */}
      <div className="mx-auto flex max-w-[1600px] items-center justify-between gap-4 px-5 py-2.5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-900 text-white">
            <FileSearch className="h-4 w-4" />
          </div>
          <div>
            <h1 className="text-sm font-semibold tracking-tight text-slate-900">ContractIQ</h1>
            <p className="text-[11px] text-slate-500">
              Contract-to-Billing Intelligence
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <div className="hidden items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] text-slate-500 md:flex">
            <Keyboard className="h-3.5 w-3.5" />
            <span>
              <kbd className="font-mono text-slate-700">J</kbd>/<kbd className="font-mono text-slate-700">K</kbd> step terms · <kbd className="font-mono text-slate-700">Esc</kbd> clear
            </span>
          </div>

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf"
            multiple
            className="hidden"
            onChange={(e) => {
              if (e.target.files && e.target.files.length > 0) {
                onUploadFiles(e.target.files);
                e.target.value = "";
              }
            }}
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            disabled={loading}
            className="flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-slate-800 disabled:opacity-50"
          >
            <Upload className="h-3.5 w-3.5" />
            Upload PDFs
          </button>
        </div>
      </div>

      {/* Dedicated Calm Sample Deal Switcher Strip */}
      <div className="border-t border-slate-100 bg-slate-50/80 px-5 py-1.5">
        <div className="mx-auto flex max-w-[1600px] items-center gap-2 overflow-x-auto">
          <span className="shrink-0 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Sample Deals
          </span>
          <div className="flex items-center gap-1.5" role="tablist" aria-label="Sample deals">
            {samples.map((s) => {
              const active = activeDealId === s.deal_id && isSampleDeal;
              return (
                <button
                  key={s.deal_id}
                  role="tab"
                  aria-selected={active}
                  onClick={() => onSelectSample(s.deal_id)}
                  disabled={loading}
                  title={s.summary}
                  className={`flex shrink-0 items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition disabled:opacity-60 ${
                    active
                      ? "border-slate-900 bg-white text-slate-900 shadow-sm"
                      : "border-transparent bg-transparent text-slate-600 hover:border-slate-200 hover:bg-white hover:text-slate-900"
                  }`}
                >
                  <span>{s.title}</span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-wide ${
                      active
                        ? "bg-slate-900 text-white"
                        : "bg-slate-200/70 text-slate-600"
                    }`}
                  >
                    {s.tag.replace("_", " ")}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </header>
  );
}
