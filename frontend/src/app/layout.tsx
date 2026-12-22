import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ContractIQ — AI Contract-to-Billing Intelligence",
  description:
    "Extract commercial terms from B2B contracts with clause-level bounding-box evidence, deterministic validation, conflict detection, and human approval.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
