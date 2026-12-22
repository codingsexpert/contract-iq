import { AlertIcon, CheckIcon } from "./icons";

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
  resolved: boolean;
  active: boolean;
  onSelect: () => void;
  onChoice: (optionId: string) => void;
  onAcceptSuggestion: () => void;
  onConfirm: () => void;
  onReopen: () => void;
}

export default function ConflictCard(p: Props) {
  const { conflict } = p;
  const chosen = conflict.options.find((o) => o.id === p.choice) || conflict.options[1];
  const isSuggestedSelected = Boolean(chosen.suggested);

  if (p.resolved) {
    return (
      <div className="conflictCard resolved" onClick={p.onSelect}>
        <span className="resolvedCheck">
          <CheckIcon size={14} />
        </span>
        <div className="resolvedText">
          <strong>
            {conflict.title}: {chosen.value}
          </strong>
          <span>{chosen.source}</span>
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

      <div className="optionList">
        {conflict.options.map((option) => (
          <button
            key={option.id}
            className={p.choice === option.id ? "optionRow selected" : "optionRow"}
            onClick={(e) => {
              e.stopPropagation();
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

      <div className="conflictActions">
        {isSuggestedSelected ? (
          <button
            className="smallPrimaryBtn"
            onClick={(e) => {
              e.stopPropagation();
              p.onConfirm();
            }}
          >
            Confirm {chosen.value}
          </button>
        ) : (
          <>
            <button
              className="smallPrimaryBtn"
              onClick={(e) => {
                e.stopPropagation();
                p.onConfirm();
              }}
            >
              Confirm {chosen.value}
            </button>
            <button
              className="ghostBtn small"
              onClick={(e) => {
                e.stopPropagation();
                p.onAcceptSuggestion();
              }}
            >
              Use suggested
            </button>
          </>
        )}
      </div>
    </div>
  );
}
