"use client";

import {
  DownloadIcon,
  FileIcon,
  HistoryIcon,
  ReceiptIcon,
  SettingsIcon,
  SparklesIcon,
} from "./icons";

export type PanelTab = "terms" | "billing" | "stripe" | "audit" | "ai" | "finance";

interface SidebarProps {
  activeTab: PanelTab;
  onSelectTab: (tab: PanelTab) => void;
  openConflictCount?: number;
  auditCount?: number;
}

const navItems: { label: string; tab: PanelTab; Icon: typeof FileIcon }[] = [
  { label: "Contracts", tab: "terms", Icon: FileIcon },
  { label: "Billing Plan", tab: "billing", Icon: ReceiptIcon },
  { label: "Finance & Ops", tab: "finance", Icon: SettingsIcon },
  { label: "Export JSON", tab: "stripe", Icon: DownloadIcon },
  { label: "AI Copilot", tab: "ai", Icon: SparklesIcon },
  { label: "History", tab: "audit", Icon: HistoryIcon },
];

export default function Sidebar({
  activeTab,
  onSelectTab,
  openConflictCount = 0,
  auditCount = 0,
}: SidebarProps) {
  return (
    <aside className="sidebar" aria-label="Workspace sidebar">
      <div className="sidebarBrand">
        <div className="logoMark" aria-hidden="true">
          C
        </div>
        <div className="brandMeta">
          <strong>ContractIQ</strong>
          <span>Billing workspace</span>
        </div>
      </div>

      <nav className="sideNav" aria-label="Primary navigation">
        {navItems.map(({ label, tab, Icon }) => {
          const active = activeTab === tab;
          const badge =
            tab === "terms" && openConflictCount > 0
              ? { count: openConflictCount, tone: "warning" }
              : tab === "audit" && auditCount > 0
              ? { count: auditCount, tone: "neutral" }
              : null;
          return (
            <button
              key={tab}
              className={active ? "navBtn active" : "navBtn"}
              title={label}
              aria-current={active ? "page" : undefined}
              onClick={() => onSelectTab(tab)}
            >
              <Icon size={17} />
              <span className="navLabel">{label}</span>
              {badge && (
                <span className={`navBadge ${badge.tone}`}>{badge.count}</span>
              )}
            </button>
          );
        })}
      </nav>

      <div className="sideBottom">
        <div className="sideUserCard">
          <div className="avatar" aria-hidden="true">
            M
          </div>
          <div className="sideUserMeta">
            <strong>Mukesh</strong>
            <span>Finance reviewer</span>
          </div>
        </div>
      </div>
    </aside>
  );
}
