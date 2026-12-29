"use client";

import { useState } from "react";
import { AlertIcon, CheckIcon, PencilIcon } from "../layout/icons";

export interface UiConflictOption {
  id: string;
  value: string;
  detail: string;
  source: string;
  rawValue: unknown;
  suggested?: boolean;
}

export interface UiConflict {
  id: string;
  fieldName: string;
  title: string;
  reason: string;
  options: [UiConflictOption, UiConflictOption];
}

interface Props {
  conflict: UiConflict;
  choice: string;
  customValue?: string;
  resolved: boolean;
  active: boolean;
  onSelect: () => void;
  onChoice: (optionId: string) => void;
  onAcceptSuggestion: () => void;
  onConfirm: () => void;
  onSaveCustom: (value: string) => void;
  onReopen: () => void;
}

export default function ConflictCard(p: Props) {
  const { conflict } = p;
  const [showCustom, setShowCustom] = useState(false);
  const [draft, setDraft] = useState(p.customValue ?? "");
  const chosen = conflict.options.find((o) => o.id === p.choice) || conflict.options[1];
  const isSuggestedSelected = Boolean(chosen.suggested);
  const isCustomResolved = p.choice === "custom" && Boolean(p.customValue?.trim());

  if (p.resolved) {
    return (
      <div className="conflictCard resolved" onClick={p.onSelect}>
        <span className="resolvedCheck">
          <CheckIcon size={14} />
        </span>
        <div className="resolvedText">
          <strong>
            {conflict.title}: {isCustomResolved ? p.customValue : chosen.value}
          </strong>
          <span>{isCustomResolved ? "Manual override" : chosen.source}</span>
        </div>
        <button
          className="textBtn"
          onClick={(e) => {
            e.stopPropagation();
            p.onReopen();
          }}
        >
          Change
        </button>
      </div>
    );
  }

  return (
    <div className={p.active ? "conflictCard active" : "conflictCard"} onClick={p.onSelect}>
      <div className="conflictHead">
        <span className="conflictTitle">
          <AlertIcon size={15} /> {conflict.title}
        </span>
        <span className="badge warning">Conflict</span>
      </div>
      <p className="conflictReason">{conflict.reason}</p>

      <div className="optionList" role="radiogroup" aria-label={conflict.title}>
        {conflict.options.map((option) => (
          <button
            key={option.id}
            role="radio"
            aria-checked={p.choice === option.id}
            className={p.choice === option.id ? "optionRow selected" : "optionRow"}
            onClick={(e) => {
              e.stopPropagation();
              setShowCustom(false);
              p.onSelect();
              p.onChoice(option.id);
            }}
          >
            <span className={p.choice === option.id ? "radioDot selected" : "radioDot"} />
            <span className="optionText">
              <span className="optionValue">
                {option.value}
                {option.suggested && <span className="badge accent">Suggested</span>}
              </span>
              <span className="optionDetail">{option.detail}</span>
            </span>
            <span className="sourceChip">{option.source}</span>
          </button>
        ))}
      </div>

      {showCustom ? (
        <div
          className="inlineEdit"
          style={{ margin: "12px 0 0", maxWidth: "100%" }}
          onClick={(e) => e.stopPropagation()}
        >
          <input
            autoFocus
            aria-label={`Custom ${conflict.title}`}
            value={draft}
            placeholder={`Enter custom ${conflict.title.toLowerCase()}...`}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && draft.trim()) {
                p.onSaveCustom(draft.trim());
                setShowCustom(false);
              } else if (e.key === "Escape") {
                setShowCustom(false);
              }
            }}
          />
          <button
            className="smallPrimaryBtn"
            disabled={!draft.trim()}
            onClick={() => {
              if (!draft.trim()) return;
              p.onSaveCustom(draft.trim());
              setShowCustom(false);
            }}
          >
            Save custom
          </button>
          <button className="ghostBtn small" onClick={() => setShowCustom(false)}>
            Cancel
          </button>
        </div>
      ) : (
        <div className="conflictActions">
          <button
            className="smallPrimaryBtn"
            onClick={(e) => {
              e.stopPropagation();
              p.onConfirm();
            }}
          >
            Confirm {chosen.value}
          </button>
          {!isSuggestedSelected && (
            <button
              className="ghostBtn small"
              onClick={(e) => {
                e.stopPropagation();
                p.onAcceptSuggestion();
              }}
            >
              Use suggested
            </button>
          )}
          <button
            className="ghostBtn small"
            onClick={(e) => {
              e.stopPropagation();
              setDraft(p.customValue ?? "");
              setShowCustom(true);
            }}
          >
            <PencilIcon size={13} /> Custom value
          </button>
        </div>
      )}
    </div>
  );
}
