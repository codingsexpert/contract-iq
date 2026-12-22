interface IconProps { size?: number }

function base(size: number) {
  return {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
  };
}

export const DashboardIcon = ({ size = 20 }: IconProps) => (
  <svg {...base(size)}><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></svg>
);
export const FileIcon = ({ size = 20 }: IconProps) => (
  <svg {...base(size)}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><path d="M14 2v6h6" /><path d="M9 13h6M9 17h6" /></svg>
);
export const ReceiptIcon = ({ size = 20 }: IconProps) => (
  <svg {...base(size)}><path d="M5 2h14v20l-2-1.5L15 22l-2-1.5L11 22l-2-1.5L7 22l-2-1.5z" /><path d="M9 8h6M9 12h6" /></svg>
);
export const DownloadIcon = ({ size = 20 }: IconProps) => (
  <svg {...base(size)}><path d="M12 3v12" /><path d="m7 11 5 5 5-5" /><path d="M4 21h16" /></svg>
);
export const HistoryIcon = ({ size = 20 }: IconProps) => (
  <svg {...base(size)}><path d="M3 12a9 9 0 1 0 3-6.7" /><path d="M3 4v5h5" /><path d="M12 7v5l3 2" /></svg>
);
export const SettingsIcon = ({ size = 20 }: IconProps) => (
  <svg {...base(size)}><path d="M4 7h9M17 7h3M4 17h3M11 17h9" /><circle cx="15" cy="7" r="2" /><circle cx="9" cy="17" r="2" /></svg>
);
export const SearchIcon = ({ size = 16 }: IconProps) => (
  <svg {...base(size)}><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
);
export const SunIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>
);
export const MoonIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}><path d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z" /></svg>
);
export const UploadIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}><path d="M12 16V4" /><path d="m6 10 6-6 6 6" /><path d="M4 20h16" /></svg>
);
export const CheckIcon = ({ size = 16 }: IconProps) => (
  <svg {...base(size)}><path d="M20 6 9 17l-5-5" /></svg>
);
export const AlertIcon = ({ size = 16 }: IconProps) => (
  <svg {...base(size)}><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" /><path d="M12 9v4M12 17h.01" /></svg>
);
export const PencilIcon = ({ size = 14 }: IconProps) => (
  <svg {...base(size)}><path d="M17 3a2.8 2.8 0 1 1 4 4L8 20l-5 1 1-5z" /></svg>
);
export const SparklesIcon = ({ size = 18 }: IconProps) => (
  <svg {...base(size)}><path d="M12 3l1.9 5.3L19 10l-5.1 1.7L12 17l-1.9-5.3L5 10l5.1-1.7z" /><path d="M19 3v3M20.5 4.5h-3" /></svg>
);
export const ShieldIcon = ({ size = 16 }: IconProps) => (
  <svg {...base(size)}><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /></svg>
);
export const DiffIcon = ({ size = 16 }: IconProps) => (
  <svg {...base(size)}><path d="M12 5v14M5 12h14" /><circle cx="6" cy="6" r="2" /><circle cx="18" cy="18" r="2" /></svg>
);
export const CpuIcon = ({ size = 16 }: IconProps) => (
  <svg {...base(size)}><rect x="6" y="6" width="12" height="12" rx="2" /><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4" /></svg>
);
export const SendIcon = ({ size = 15 }: IconProps) => (
  <svg {...base(size)}><path d="M22 2 11 13" /><path d="M22 2l-7 20-4-9-9-4 20-7z" /></svg>
);
