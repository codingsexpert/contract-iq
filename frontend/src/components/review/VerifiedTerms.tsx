"use client";

import { useState } from "react";
import { CheckIcon, PencilIcon } from "../layout/icons";
import type { ClauseEvidence } from "@/types/contract";

export interface VerifiedTermItem {
  key: string;
  label: string;
  value: string;
  source: string;
  sourceDocId?: string;
  group: "Parties & dates" | "Pricing & payment" | "Renewal";
  evidence: ClauseEvidence | null;
}

interface VerifiedTermsProps {
  items: VerifiedTermItem[];
  overrides: Record<string, string>;
  activeDocId?: string;
  title?: string;
  onOverrideChange: (key: string, val: string) => void;
  onJumpToEvidence: (ev: ClauseEvidence | null, label: string) => void;
}

export default function VerifiedTerms({
  items,
  overrides,
  activeDocId,
  title = "Agreed across documents",
  onOverrideChange,
  onJumpToEvidence,
}: VerifiedTermsProps) {
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const groups: VerifiedTermItem["group"][] = [
    "Parties & dates",
    "Pricing & payment",
    "Renewal",
  ];

  return (
    <section className="card">
      <div className="cardHead" style={{ marginBottom: 8 }}>
        <div>
          <p className="sectionLabel">Verified terms</p>
          <h2>{title}</h2>
        </div>
        <span className="badge success">{items.length} terms</span>
      </div>

      {groups.map((groupName) => {
        const groupItems = items.filter((item) => item.group === groupName);
        if (groupItems.length === 0) return null;
        return (
          <details key={groupName} className="termsGroup" open>
            <summary>{groupName}</summary>
            {groupItems.map((item) => {
              const hasOverride = (overrides[item.key] ?? "").trim() !== "";
              const isEditing = editingKey === item.key;
              const isFromActiveDoc = Boolean(activeDocId) && item.sourceDocId === activeDocId;
              return (
                <div key={item.key}>
                  <div
                    className={isFromActiveDoc ? "termRow docMatch" : "termRow"}
                    role="button"
                    tabIndex={0}
                    onClick={() => onJumpToEvidence(item.evidence, item.label)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onJumpToEvidence(item.evidence, item.label);
                      }
                    }}
                  >
                    <span className="termCheck">
                      <CheckIcon size={14} />
                    </span>
                    <span className="termLabel">{item.label}</span>
                    <strong className="termValue">
                      {hasOverride ? overrides[item.key] : item.value}
                      {hasOverride && (
                        <span className="badge accent" style={{ marginLeft: 8 }}>
                          Edited
                        </span>
                      )}
                    </strong>
                    <span className="sourceChip">{item.source}</span>
                    <button
                      className="editBtn"
                      title={`Edit ${item.label}`}
                      aria-label={`Edit ${item.label}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        setEditingKey(isEditing ? null : item.key);
                      }}
                    >
                      <PencilIcon size={14} />
                    </button>
                  </div>
                  {isEditing && (
                    <div className="inlineEdit">
                      <input
                        autoFocus
                        aria-label={`Edit ${item.label}`}
                        value={overrides[item.key] ?? ""}
                        placeholder={`New value (current: ${item.value})`}
                        onChange={(e) => onOverrideChange(item.key, e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === "Escape") setEditingKey(null);
                        }}
                      />
                      {hasOverride && (
                        <button
                          className="ghostBtn small"
                          onClick={() => {
                            onOverrideChange(item.key, "");
                            setEditingKey(null);
                          }}
                        >
                          Reset
                        </button>
                      )}
                      <button
                        className="smallPrimaryBtn"
                        onClick={() => setEditingKey(null)}
                      >
                        Done
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </details>
        );
      })}
    </section>
  );
}
