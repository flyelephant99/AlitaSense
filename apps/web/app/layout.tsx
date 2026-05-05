import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Noto_Serif_SC, Space_Grotesk } from "next/font/google";

import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
  display: "swap",
});

const spaceGrotesk = Space_Grotesk({
  subsets: ["latin"],
  variable: "--font-space-grotesk",
  weight: ["400", "500", "600", "700"],
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-jetbrains",
  weight: ["400", "500", "700"],
  display: "swap",
});

const notoSerifSC = Noto_Serif_SC({
  subsets: ["latin"],
  variable: "--font-noto-serif-sc",
  weight: ["400", "600", "900"],
  display: "swap",
});

export const metadata: Metadata = {
  title: "AlitaSense · 本体智能问数",
  description: "蓝象工商数据 · OWL 2 QL 本体 · 对话式智能问数 Agent",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="zh-CN"
      data-theme="dark"
      className={`${inter.variable} ${spaceGrotesk.variable} ${jetbrainsMono.variable} ${notoSerifSC.variable}`}
    >
      <body>
        <div className="ambient" />
        {children}
      </body>
    </html>
  );
}
