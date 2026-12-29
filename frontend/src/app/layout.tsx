import type { Metadata } from "next";
import "../styles/tokens.css";
import "../styles/workspace.css";
import "../styles/panels.css";
import "../styles/responsive.css";

export const metadata: Metadata = {
  title: "ContractIQ — Verified Billing Plans",
  description: "Turn signed contracts into verified billing plans.",
};

const themeScript =
  "(function(){try{var t=localStorage.getItem('contractiq-theme');" +
  "if(t==='dark'){document.documentElement.classList.add('dark')}}catch(e){}})();";

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          href="https://fonts.googleapis.com/css2?family=Google+Sans:ital,opsz,wght@0,17..18,400..700;1,17..18,400..700&display=swap"
          rel="stylesheet"
        />
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
