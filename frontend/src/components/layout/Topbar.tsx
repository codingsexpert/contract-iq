"use client";

import { useEffect, useRef, useState } from "react";
import { MoonIcon, SearchIcon, SunIcon, UploadIcon } from "./icons";
import type { SampleDealMeta } from "@/types/contract";

type Theme = "light" | "dark";

interface TopbarProps {
  customerName: string;
  samples: SampleDealMeta[];
  activeDealId: string;
  isSampleDeal: boolean;
  isLoadingDeal: boolean;
  isUploading: boolean;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  onSelectSample: (dealId: string) => void;
  onUploadFiles: (files: FileList) => void;
}

export default function Topbar({
  customerName,
  samples,
  activeDealId,
  isSampleDeal,
  isLoadingDeal,
  isUploading,
  searchQuery,
  onSearchChange,
  onSelectSample,
  onUploadFiles,
}: TopbarProps) {
  const [theme, setTheme] = useState<Theme>("light");
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setTheme(document.documentElement.classList.contains("dark") ? "dark" : "light");
  }, []);

  function apply(next: Theme) {
    setTheme(next);
    document.documentElement.classList.toggle("dark", next === "dark");
    try {
      localStorage.setItem("contractiq-theme", next);
    } catch {
      // ignore storage issues
    }
  }

  return (
    <header className="topbar">
      <div className="breadcrumb">
        <span>Contracts</span>
        <span className="crumbSep">/</span>
        <strong>{customerName || "Select a deal"}</strong>
      </div>

      <div className="topbarActions">
        <div className="searchBox">
          <SearchIcon size={15} />
          <input
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Filter terms..."
            aria-label="Filter terms"
          />
        </div>

        <div className="selectWrap">
          <select
            className="demoSelect"
            value={isSampleDeal ? activeDealId : ""}
            onChange={(e) => {
              if (e.target.value) onSelectSample(e.target.value);
            }}
            disabled={isLoadingDeal}
            aria-label="Select deal"
          >
            {!isSampleDeal && (
              <option value="">
                {customerName ? `${customerName} (Uploaded)` : "Uploaded Deal"}
              </option>
            )}
            {samples.map((s) => (
              <option key={s.deal_id} value={s.deal_id}>
                {s.title}
              </option>
            ))}
          </select>
          <svg
            className="selectChevron"
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="m6 9 6 6 6-6" />
          </svg>
        </div>

        <span className="topbarSep" aria-hidden="true" />

        <div className="themeToggle" role="group" aria-label="Theme">
          <button
            className={theme === "light" ? "themeBtn active" : "themeBtn"}
            onClick={() => apply("light")}
            aria-pressed={theme === "light"}
            aria-label="Light theme"
          >
            <SunIcon size={14} /> <span className="themeLabelText">Light</span>
          </button>
          <button
            className={theme === "dark" ? "themeBtn active" : "themeBtn"}
            onClick={() => apply("dark")}
            aria-pressed={theme === "dark"}
            aria-label="Dark theme"
          >
            <MoonIcon size={14} /> <span className="themeLabelText">Dark</span>
          </button>
        </div>

        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf"
          multiple
          style={{ display: "none" }}
          onChange={(e) => {
            if (e.target.files && e.target.files.length > 0) {
              onUploadFiles(e.target.files);
              e.target.value = "";
            }
          }}
        />
        <button
          className="uploadBtn"
          disabled={isUploading}
          onClick={() => fileInputRef.current?.click()}
          title="Upload one or more contract PDFs (MSA, Order Form, Amendment)"
        >
          {isUploading ? (
            <>
              <span className="spinIcon" aria-hidden="true">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4">
                  <path d="M21 12a9 9 0 1 1-6.219-8.56" />
                </svg>
              </span>
              Analyzing...
            </>
          ) : (
            <>
              <UploadIcon size={14} /> Upload PDF
            </>
          )}
        </button>
      </div>
    </header>
  );
}
