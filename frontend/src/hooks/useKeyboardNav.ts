"use client";

import { useEffect, useRef } from "react";

interface KeyboardNavOptions {
  conflictIds: string[];
  selectedConflictId: string;
  onStepConflict: (conflictId: string) => void;
  onClearHighlight: () => void;
}

/** Single stable global keydown listener for J/K conflict stepping and Esc clear. */
export function useKeyboardNav(opts: KeyboardNavOptions) {
  const optsRef = useRef(opts);
  optsRef.current = opts;

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (e.key === "Escape") {
        optsRef.current.onClearHighlight();
        return;
      }
      const { conflictIds, selectedConflictId, onStepConflict } = optsRef.current;
      if (conflictIds.length === 0) return;
      const key = e.key.toLowerCase();
      if (key === "j" || key === "k") {
        const dir = key === "j" ? 1 : -1;
        const currIdx = Math.max(0, conflictIds.indexOf(selectedConflictId));
        const nextIdx = (currIdx + dir + conflictIds.length) % conflictIds.length;
        onStepConflict(conflictIds[nextIdx]);
      }
    }

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
}
