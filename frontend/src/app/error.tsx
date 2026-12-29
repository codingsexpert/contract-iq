"use client";

import { useEffect } from "react";
import { AlertIcon } from "@/components/layout/icons";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("ContractIQ UI boundary caught:", error);
  }, [error]);

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "grid",
        placeItems: "center",
        padding: 24,
        background: "var(--bg)",
        color: "var(--text)",
      }}
    >
      <div className="card" style={{ maxWidth: 460, width: "100%", textAlign: "center" }}>
        <div style={{ display: "inline-flex", color: "var(--danger)", marginBottom: 10 }}>
          <AlertIcon size={24} />
        </div>
        <h2 style={{ margin: "0 0 8px", fontSize: 18 }}>Something went wrong</h2>
        <p className="cardNote" style={{ margin: "0 0 18px" }}>
          {error.message || "An unexpected client error occurred while rendering ContractIQ."}
        </p>
        <div style={{ display: "flex", gap: 8, justifyContent: "center" }}>
          <button className="primaryBtn" onClick={reset}>
            Try again
          </button>
          <button className="ghostBtn" onClick={() => window.location.reload()}>
            Reload app
          </button>
        </div>
      </div>
    </div>
  );
}
