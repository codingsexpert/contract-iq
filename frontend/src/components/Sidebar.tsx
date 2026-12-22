"use client";

import {
  DashboardIcon,
  DownloadIcon,
  FileIcon,
  HistoryIcon,
  ReceiptIcon,
  SettingsIcon,
} from "./icons";

export type PanelTab = "terms" | "billing" | "stripe" | "audit";

interface SidebarProps {
  activeTab: PanelTab;
  onSelectTab: (tab: PanelTab) => void;
}

const navItems: { label: string; tab: PanelTab; Icon: typeof FileIcon }[] = [
  { label: "Dashboard", tab: "terms", Icon: DashboardIcon },
  { label: "Contracts", tab: "terms", Icon: FileIcon },
  { label: "Billing Plans", tab: "billing", Icon: ReceiptIcon },
  { label: "Exports", tab: "stripe", Icon: DownloadIcon },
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
          const active =
            (label === "Contracts" && activeTab === "terms") ||
            (label === "Billing Plans" && activeTab === "billing") ||
            (label === "Exports" && activeTab === "stripe") ||
            (label === "History" && activeTab === "audit");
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
        <button className="navBtn" title="Settings" aria-label="Settings">
          <SettingsIcon size={20} />
        </button>
        <div className="avatar" title="Mukesh">
          M
        </div>
      </div>
    </aside>
  );
}
