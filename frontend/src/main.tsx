import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Outlet, Route, Routes } from "react-router";
import { CollapseHandle } from "./components/ui";
import "./index.css";
import { AnalystPage } from "./pages/Analyst";
import { CompaniesPage, CompanyPage } from "./pages/Companies";
import { CompanyProfilePage } from "./pages/CompanyProfile";
import { DataStatusPage } from "./pages/DataStatus";
import { GraphExplorerPage } from "./pages/GraphExplorer";
import { OverviewPage } from "./pages/Overview";
import { TenderPage } from "./pages/TenderDetail";
import { TendersPage } from "./pages/Tenders";

const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000, retry: 1, refetchOnWindowFocus: false } } });

const NAV = [
  ["/", "Overview"], ["/tenders", "Tenders"], ["/companies", "Companies"], ["/graph", "Knowledge Graph"],
  ["/analyst", "AI Analyst"], ["/company-profile", "My Company"], ["/data-status", "Data Status"],
] as const;

function Mark() {
  return (
    <svg viewBox="0 0 32 32" className="size-6" aria-hidden="true">
      <rect width="32" height="32" rx="7" fill="var(--color-board)" />
      <path d="M9 22 16 10l7 12" stroke="var(--color-board-type)" strokeWidth="2.2" fill="none" />
      <g fill="var(--color-accent)"><circle cx="9" cy="22" r="3" /><circle cx="16" cy="10" r="3" /><circle cx="23" cy="22" r="3" /></g>
    </svg>
  );
}

function Shell() {
  const [open, setOpen] = useState(false);
  // Collapsing the navigation on wide screens leaves a rail with the logo; the choice is remembered.
  const [wide, setWide] = useState(() => localStorage.getItem("nav") !== "collapsed");
  const toggleNav = () => setWide((w) => { localStorage.setItem("nav", w ? "collapsed" : "open"); return !w; });
  const links = NAV.map(([to, label]) => (
    <NavLink key={to} to={to} end={to === "/"} onClick={() => setOpen(false)}
      className={({ isActive }) => `block rounded-[var(--radius-input)] px-3 py-1.5 text-sm font-medium ${isActive
        ? "bg-cotton text-ink shadow-[var(--shadow-card)] ring-1 ring-rule" : "text-ink-2 hover:bg-paper-3"}`}>
      {label}
    </NavLink>
  ));
  return (
    <div className={`min-h-dvh lg:grid ${wide ? "lg:grid-cols-[13.5rem_minmax(0,1fr)]" : "lg:grid-cols-[3rem_minmax(0,1fr)]"}`}>
      <a href="#main" className="visually-hidden focus:not-sr-only">Skip to content</a>
      <aside className="border-rule bg-paper-2 lg:sticky lg:top-0 lg:h-dvh lg:border-r">
        <div className={`flex items-center justify-between px-4 py-3 lg:py-4 ${wide ? "" : "lg:flex-col lg:gap-3 lg:px-0"}`}>
          <NavLink to="/" className="flex items-center gap-2 font-semibold tracking-[-0.02em]" aria-label="TenderGraph"><Mark /><span className={wide ? "" : "lg:hidden"}>TenderGraph</span></NavLink>
          <button className="btn btn-sm lg:hidden" aria-expanded={open} aria-controls="nav" onClick={() => setOpen((o) => !o)}>Menu</button>
          <div className="hidden lg:block"><CollapseHandle side="left" open={wide} name="navigation" onToggle={toggleNav} /></div>
        </div>
        <nav id="nav" aria-label="Main" className={`${open ? "block" : "hidden"} space-y-0.5 px-2 pb-3 ${wide ? "lg:block" : ""}`}>{links}</nav>
        <p className={`hidden px-4 pt-4 text-xs leading-relaxed text-muted ${wide ? "lg:block" : ""}`}>
          Public data from DNCP Paraguay (OCDS), 2024–2026, IT equipment and services.
        </p>
      </aside>
      <main id="main" className="min-w-0 px-4 py-5 sm:px-6 lg:px-8 lg:py-6">
        <Outlet />
      </main>
    </div>
  );
}

function NotFound() {
  return <div className="panel p-6"><h1 className="text-xl">Page not found</h1><p className="mt-1 text-sm text-muted">Use the menu to continue.</p></div>;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<OverviewPage />} />
            <Route path="tenders" element={<TendersPage />} />
            <Route path="tenders/:ocid" element={<TenderPage />} />
            <Route path="companies" element={<CompaniesPage />} />
            <Route path="companies/:id" element={<CompanyPage />} />
            <Route path="graph" element={<GraphExplorerPage />} />
            <Route path="analyst" element={<AnalystPage />} />
            <Route path="company-profile" element={<CompanyProfilePage />} />
            <Route path="data-status" element={<DataStatusPage />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
