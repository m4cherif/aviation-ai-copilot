"use client";

import {
  BookOpen, Compass, FileText, GitCompareArrows, MessageSquareText, TableProperties, Workflow,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";
import { resource } from "@/lib/api";
import type { Status } from "@/lib/types";
import { useResource } from "@/lib/use-resource";
import { ModeBadge } from "./mode-badge";

const PAGES = [
  { href: "/", label: "Copilot", icon: MessageSquareText },
  { href: "/data/", label: "Data Explorer", icon: TableProperties },
  { href: "/optimization/", label: "Optimization Intelligence", icon: GitCompareArrows },
  { href: "/knowledge/", label: "Knowledge Base", icon: BookOpen },
  { href: "/reports/", label: "Reports", icon: FileText },
  { href: "/studio/", label: "Agent Studio", icon: Workflow },
  { href: "/methodology/", label: "Methodology", icon: Compass },
];

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname().replace(/\/?$/, "/");
  const status = useResource<Status>(resource("/api/v1/status", "status.json"));
  const nav = useRef<HTMLElement>(null);
  useEffect(() => {
    // On small screens the page list scrolls sideways; show the current page in it.
    const bar = nav.current;
    const link = bar?.querySelector<HTMLElement>("[aria-current=page]");
    if (bar && link) bar.scrollLeft = link.offsetLeft - (bar.clientWidth - link.clientWidth) / 2;
  }, [path]);
  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:p-3">
        Skip to content
      </a>
      <header className="no-print border-b border-line bg-surface">
        <div className="mx-auto flex max-w-[88rem] flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-3 lg:px-6">
          <div>
            <p className="text-lg leading-tight font-bold">Aviation AI Copilot</p>
            <p className="text-xs text-soft">
              Intelligent Aviation Analytics and Operational Decision Support
            </p>
          </div>
          <ModeBadge status={status.data} error={status.error} />
        </div>
      </header>
      <div className="mx-auto flex w-full max-w-[88rem] flex-1 flex-col lg:flex-row">
        <nav
          ref={nav}
          aria-label="Pages"
          className="no-print relative flex shrink-0 gap-1 overflow-x-auto border-b border-line px-3 py-2 lg:w-60 lg:flex-col lg:overflow-visible lg:border-r lg:border-b-0 lg:py-6"
        >
          {PAGES.map(({ href, label, icon: Icon }) => {
            const active = path === href;
            return (
              <Link
                key={href}
                href={href}
                // Exports built on Windows name the prefetch files wrongly (Next 16.5), so skip them.
                prefetch={false}
                aria-current={active ? "page" : undefined}
                className={`flex items-center gap-2.5 rounded px-3 py-2 text-sm whitespace-nowrap ${
                  active ? "bg-accent text-accent-ink" : "hover:bg-tool"
                }`}
              >
                <Icon aria-hidden size={17} className="shrink-0" />
                {label}
              </Link>
            );
          })}
        </nav>
        <main id="main" className="min-w-0 flex-1 px-4 py-6 lg:px-8">
          {children}
        </main>
      </div>
      <footer className="border-t border-line bg-surface text-xs text-soft">
        <div className="mx-auto flex max-w-[88rem] flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-4 lg:px-6">
          <p>
            Research prototype. Not certified for flight, dispatch, air traffic or safety decisions.
          </p>
          <p>
            Developed by Mohamed Cherif ·{" "}
            <a className="underline" href="https://github.com/m4cherif">
              github.com/m4cherif
            </a>
          </p>
        </div>
      </footer>
    </div>
  );
}
