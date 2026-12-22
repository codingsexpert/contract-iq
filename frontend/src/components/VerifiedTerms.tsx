"use client";

import { useState } from "react";
import { CheckIcon, PencilIcon } from "./icons";
import type { ClauseEvidence } from "@/types/contract";

export interface VerifiedTermItem {
  key: string;
  label: string;
  value: string;
  source: string;
  group: "Parties & dates" | "Pricing & payment" | "Renewal";
  evidence: ClauseEvidence | null;
}

interface VerifiedTermsProps {
  items: VerifiedTermItem[];
  overrides: Record<string, string>;
  onOverrideChange: (key: string, val: string) => void;
  onJumpToEvidence: (ev: ClauseEvidence | null, label: string) => void;
}

export default function VerifiedTerms({
  items,
  overrides,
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
          <h2>No conflicts found</h2>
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
              return (
                <div key={item.key}>
                  <div
                    className="termRow"
                    onClick={() => onJumpToEvidence(item.evidence, item.label)}
                  >
                    <span className="termCheck">
                      <CheckIcon size={14} />
                    </span>
                    <span className="termLabel">{item.label}</span>
                    <strong className="termValue">
                      {hasOverride ? overrides[item.key] : item.value}
                    </strong>
                    <span className="sourceChip">{item.source}</span>
                    <button
                      className="editBtn"
                      title="Edit"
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
                        value={overrides[item.key] ?? ""}
                        placeholder={`Override ${item.label}...`}
                        onChange={(e) => onOverrideChange(item.key, e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === "Escape") setEditingKey(null);
                        }}
                      />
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
