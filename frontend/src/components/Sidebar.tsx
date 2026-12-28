"use client";

import {
  DownloadIcon,
  FileIcon,
  HistoryIcon,
  ReceiptIcon,
  SparklesIcon,
} from "./icons";

export type PanelTab = "terms" | "billing" | "stripe" | "audit" | "ai";

interface SidebarProps {
  activeTab: PanelTab;
  onSelectTab: (tab: PanelTab) => void;
}

const navItems: { label: string; tab: PanelTab; Icon: typeof FileIcon }[] = [
  { label: "Contracts", tab: "terms", Icon: FileIcon },
  { label: "Billing Plans", tab: "billing", Icon: ReceiptIcon },
  { label: "Exports", tab: "stripe", Icon: DownloadIcon },
  { label: "AI Copilot", tab: "ai", Icon: SparklesIcon },
  { label: "History", tab: "audit", Icon: HistoryIcon },
];

export default function Sidebar({ activeTab, onSelectTab }: SidebarProps) {
  return (
    <aside className="sidebar">
      <div className="logoMark" title="ContractIQ">
        C
      </div>
      <nav className="sideNav" aria-label="Primary navigation">
        {navItems.map(({ label, tab, Icon }) => {
          const active = activeTab === tab;
          return (
            <button
              key={label}
              className={active ? "navBtn active" : "navBtn"}
              title={label}
              aria-label={label}
              onClick={() => onSelectTab(tab)}
            >
              <Icon size={20} />
            </button>
          );
        })}
      </nav>
      <div className="sideBottom">
        <div className="avatar" title="Mukesh">
          M
        </div>
      </div>
    </aside>
  );
}
