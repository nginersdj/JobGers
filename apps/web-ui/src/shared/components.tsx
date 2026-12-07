import { useQuery } from "@tanstack/react-query";
import { Dialog as RadixDialog, Toast as RadixToast } from "radix-ui";
import type { ReactNode } from "react";
import { fetchServiceHealth, type ServiceHealthItem } from "./apiClient";
import { FEATURE_FLAGS, navigate } from "./routes";
import { useOfflineStatus } from "./useOfflineStatus";

export type BadgeVariant = "default" | "success" | "warning" | "error" | "info";
const BADGE_CLASSES: Record<BadgeVariant, string> = {
  default: "bg-slate-100 text-slate-800 border-slate-300",
  success: "bg-emerald-50 text-emerald-900 border-emerald-300",
  warning: "bg-amber-50 text-amber-900 border-amber-300",
  error: "bg-red-50 text-red-900 border-red-300",
  info: "bg-blue-50 text-blue-900 border-blue-300",
};

export function Badge({ children, variant = "default", className = "" }: { children: ReactNode; variant?: BadgeVariant; className?: string }) {
  return <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${BADGE_CLASSES[variant]} ${className}`.trim()}>{children}</span>;
}

export function Dialog({ open, onOpenChange, title, description, children }: { open: boolean; onOpenChange: (open: boolean) => void; title: string; description?: string; children: ReactNode }) {
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-40 bg-slate-900/50" />
        <RadixDialog.Content className="fixed top-1/2 left-1/2 z-50 w-full max-w-lg -translate-x-1/2 -translate-y-1/2 rounded-lg border border-slate-200 bg-white p-6 shadow-xl">
          <div className="flex items-start justify-between gap-4">
            <RadixDialog.Title className="text-lg font-semibold text-slate-900">{title}</RadixDialog.Title>
            <RadixDialog.Close asChild>
              <button type="button" aria-label="Close dialog" className="rounded px-2 py-1 text-sm font-medium text-slate-700 hover:bg-slate-100">Close</button>
            </RadixDialog.Close>
          </div>
          {description ? <RadixDialog.Description className="mt-2 text-sm text-slate-700">{description}</RadixDialog.Description> : null}
          <div className="mt-4">{children}</div>
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}

export function Drawer({ open, onOpenChange, title, description, children }: { open: boolean; onOpenChange: (open: boolean) => void; title: string; description?: string; children: ReactNode }) {
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-40 bg-slate-900/40" />
        <RadixDialog.Content aria-label={title} className="fixed top-0 right-0 z-50 flex h-full w-full max-w-md flex-col border-l border-slate-200 bg-white p-6 shadow-2xl">
          <div className="flex items-center justify-between border-b border-slate-200 pb-3">
            <div>
              <RadixDialog.Title className="text-lg font-semibold text-slate-900">{title}</RadixDialog.Title>
              {description ? <RadixDialog.Description className="text-xs text-slate-600">{description}</RadixDialog.Description> : null}
            </div>
            <RadixDialog.Close asChild>
              <button type="button" aria-label="Close drawer" className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-100">Close</button>
            </RadixDialog.Close>
          </div>
          <div className="mt-4 flex-1 overflow-y-auto">{children}</div>
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}

export function Toast({ open, onOpenChange, title, description, variant = "default" }: { open: boolean; onOpenChange: (open: boolean) => void; title: string; description?: string; variant?: "default" | "success" | "error" }) {
  const cls = variant === "error" ? "border-red-300 bg-red-50 text-red-950" : variant === "success" ? "border-emerald-300 bg-emerald-50 text-emerald-950" : "border-slate-300 bg-white text-slate-900";
  return (
    <RadixToast.Provider swipeDirection="right">
      <RadixToast.Root open={open} onOpenChange={onOpenChange} className={`rounded-lg border p-4 shadow-lg ${cls}`}>
        <RadixToast.Title className="text-sm font-semibold">{title}</RadixToast.Title>
        {description ? <RadixToast.Description className="mt-1 text-xs">{description}</RadixToast.Description> : null}
      </RadixToast.Root>
      <RadixToast.Viewport className="fixed right-4 bottom-4 z-50 flex w-80 flex-col gap-2" />
    </RadixToast.Provider>
  );
}

export function HealthIndicator({ items }: { items?: ServiceHealthItem[] }) {
  const { isOffline } = useOfflineStatus();
  const { data } = useQuery({ queryKey: ["service-health"], queryFn: ({ signal }) => fetchServiceHealth(signal), enabled: !items && !isOffline, refetchInterval: 30_000, retry: false });
  const resolved = items ?? data ?? [];
  const totalCount = resolved.length || 6;
  const readyCount = resolved.filter((s) => s.ready).length;
  const variant: BadgeVariant = resolved.length === 0 ? "default" : readyCount === totalCount ? "success" : readyCount > 0 ? "warning" : "error";
  const titleText = resolved.length > 0 ? resolved.map((s) => `${s.label}: ${s.ready ? "ready" : s.status}`).join(" | ") : "Checking local services";
  return (
    <div aria-label={`Local services health: ${readyCount} of ${totalCount} ready`} title={titleText}>
      <Badge variant={variant}>Services: {readyCount}/{totalCount} Ready</Badge>
    </div>
  );
}

export function OfflineBanner({ isOffline: forcedOffline }: { isOffline?: boolean }) {
  const detected = useOfflineStatus();
  if (!(forcedOffline ?? detected.isOffline)) return null;
  return (
    <div role="status" aria-live="polite" className="border-b border-amber-300 bg-amber-50 px-6 py-2.5 text-sm font-medium text-amber-950">
      You are offline. Saved jobs, packs, and tracked applications remain viewable and editable; external actions (Fetch New Jobs, cloud AI generation, Email Check) are paused until you reconnect.
    </div>
  );
}

export function Layout({ currentPath, headerActions, children }: { currentPath: string; headerActions?: ReactNode; children: ReactNode }) {
  const navItems = [
    { path: "/setup", label: "Setup Wizard", visible: true },
    { path: "/feed", label: "Daily Feed", visible: true },
    { path: "/pack", label: "Application Pack", visible: true },
    { path: "/tracker", label: "Tracker", visible: true },
    { path: "/outreach", label: "Outreach", visible: FEATURE_FLAGS.outreachEnabled },
    { path: "/insights", label: "Insights", visible: FEATURE_FLAGS.insightsEnabled },
    { path: "/settings", label: "Settings", visible: true },
  ];
  return (
    <div className="min-h-screen min-w-[1280px] bg-slate-50 text-slate-900">
      <a href="#main-content" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-blue-700 focus:px-3 focus:py-2 focus:text-sm focus:font-semibold focus:text-white">Skip to main content</a>
      <header className="flex h-16 items-center justify-between border-b border-slate-200 bg-white px-6">
        <div className="flex items-center gap-4">
          <button type="button" onClick={() => navigate("/")} className="text-left text-lg font-bold tracking-tight text-slate-900 hover:text-blue-700">Jobgers</button>
          <span className="text-xs font-medium text-slate-600">Personal India Job Search Workspace</span>
        </div>
        <div className="flex items-center gap-4"><HealthIndicator />{headerActions}</div>
      </header>
      <OfflineBanner />
      <div className="flex min-h-[calc(100vh-4rem)]">
        <aside className="w-60 shrink-0 border-r border-slate-200 bg-white p-4">
          <nav aria-label="Primary navigation" className="flex flex-col gap-1">
            {navItems.filter((i) => i.visible).map((item) => {
              const isActive = currentPath === item.path || (item.path === "/feed" && currentPath === "/") || (item.path !== "/" && currentPath.startsWith(`${item.path}/`));
              return (
                <button key={item.path} type="button" aria-current={isActive ? "page" : undefined} onClick={() => navigate(item.path)} className={`w-full rounded-md px-3 py-2 text-left text-sm font-medium transition-colors ${isActive ? "bg-blue-700 text-white" : "text-slate-800 hover:bg-slate-100 hover:text-slate-950"}`}>
                  {item.label}
                </button>
              );
            })}
          </nav>
        </aside>
        <main id="main-content" className="flex-1 p-8"><div className="mx-auto max-w-5xl">{children}</div></main>
      </div>
    </div>
  );
}
