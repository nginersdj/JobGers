import { Suspense, useState, type ComponentType, type LazyExoticComponent } from "react";
import { NotificationBell, NotificationDrawer } from "./features/notifications/NotificationDrawer";
import { SettingsPage } from "./features/settings/SettingsPage";
import { SetupWizard } from "./features/setup/SetupWizard";
import { Layout } from "./shared/components";
import { FEATURE_FLAGS, navigate, resolveFeatureSlot, usePathname, type FeatureSlotName } from "./shared/routes";

const SLOT_COMPONENTS: Record<FeatureSlotName, LazyExoticComponent<ComponentType> | null> = {
  feed: resolveFeatureSlot("feed"),
  pack: resolveFeatureSlot("pack"),
  tracker: resolveFeatureSlot("tracker"),
  outreach: resolveFeatureSlot("outreach"),
  insights: resolveFeatureSlot("insights"),
};

const FEATURE_ROUTES: ReadonlyArray<{ prefix: string; slot: FeatureSlotName; title: string; phaseHint: string; enabled: boolean }> = [
  { prefix: "/feed", slot: "feed", title: "Daily Job Feed", phaseHint: "PH-12", enabled: true },
  { prefix: "/pack", slot: "pack", title: "Application Pack Editor", phaseHint: "PH-13", enabled: true },
  { prefix: "/tracker", slot: "tracker", title: "Application Tracker", phaseHint: "PH-14", enabled: true },
  { prefix: "/outreach", slot: "outreach", title: "Cold Outreach", phaseHint: "PH-17", enabled: FEATURE_FLAGS.outreachEnabled },
  { prefix: "/insights", slot: "insights", title: "Insights & Follow-Ups", phaseHint: "PH-17", enabled: FEATURE_FLAGS.insightsEnabled },
];

function FeatureSlotView({ slot, title, phaseHint }: { slot: FeatureSlotName; title: string; phaseHint: string }) {
  const LazyFeature = SLOT_COMPONENTS[slot];
  if (!LazyFeature) {
    return (
      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h1 className="text-xl font-bold text-slate-900">{title}</h1>
        <p className="mt-2 text-sm text-slate-600">
          This workspace view ({phaseHint}) is not mounted yet. Complete your initial profile in the Setup Wizard while feature modules are being installed.
        </p>
        <button type="button" onClick={() => navigate("/setup")} className="mt-4 rounded bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800">
          Open Setup Wizard
        </button>
      </section>
    );
  }
  return (
    <Suspense fallback={<p role="status" className="text-sm text-slate-600">Loading {title}...</p>}>
      <LazyFeature />
    </Suspense>
  );
}

export function App() {
  const pathname = usePathname();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const matchedSlot = pathname === "/" ? FEATURE_ROUTES[0] : FEATURE_ROUTES.find((r) => r.enabled && (pathname === r.prefix || pathname.startsWith(`${r.prefix}/`)));

  return (
    <Layout currentPath={pathname} headerActions={<NotificationBell onClick={() => setDrawerOpen(true)} />}>
      {pathname === "/setup" ? <SetupWizard /> : pathname === "/settings" ? <SettingsPage /> : matchedSlot ? <FeatureSlotView {...matchedSlot} /> : (
        <section className="rounded-lg border border-slate-200 bg-white p-6">
          <h1 className="text-xl font-bold text-slate-900">Page Not Found</h1>
          <p className="mt-2 text-sm text-slate-600">No workspace route matches <code className="font-mono">{pathname}</code>.</p>
          <div className="mt-4 flex gap-3">
            <button type="button" onClick={() => navigate("/setup")} className="rounded bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800">Go to Setup Wizard</button>
            <button type="button" onClick={() => navigate("/feed")} className="rounded border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-100">Go to Daily Feed</button>
          </div>
        </section>
      )}
      <NotificationDrawer open={drawerOpen} onOpenChange={setDrawerOpen} />
    </Layout>
  );
}

export default App;
