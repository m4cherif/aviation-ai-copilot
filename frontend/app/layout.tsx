import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "@fontsource/b612/400.css";
import "@fontsource/b612/700.css";
import "@fontsource/b612-mono/400.css";
import "katex/dist/katex.min.css";
import "./globals.css";
import { Shell } from "@/components/shell";

export const metadata: Metadata = {
  title: { default: "Aviation AI Copilot", template: "%s · Aviation AI Copilot" },
  description: "Intelligent Aviation Analytics and Operational Decision Support",
  authors: [{ name: "Mohamed Cherif", url: "https://github.com/m4cherif" }],
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f4f6f5" },
    { media: "(prefers-color-scheme: dark)", color: "#0f1a1e" },
  ],
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
