import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { clearAllPersonalData, extractErrorMessage, fetchServiceHealth, getRecentCorrelationIds, type ClearAllResponse } from "../../shared/apiClient";
import { Dialog } from "../../shared/components";
import { formatIstDateTime } from "../../shared/formatters";
import { FEATURE_FLAGS } from "../../shared/routes";
import { useOfflineStatus } from "../../shared/useOfflineStatus";

export function ClearDataModal({ open, onOpenChange, onCleared }: { open: boolean; onOpenChange: (open: boolean) => void; onCleared?: (result: ClearAllResponse) => void }) {
  const queryClient = useQueryClient();
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const clearMutation = useMutation({
    mutationFn: clearAllPersonalData,
    onSuccess: async (result) => {
      setErrorMessage(null);
      await queryClient.invalidateQueries();
      onCleared?.(result);
      onOpenChange(false);
    },
    onError: (err) => setErrorMessage(extractErrorMessage(err, "Could not delete personal data—please retry.")),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => { if (!clearMutation.isPending) { setErrorMessage(null); onOpenChange(next); } }}
      title="Confirm Clear All Personal Data"
      description="This permanently removes your master resume, preferences, watched job sources, feed listings, tailored packs, tracked applications, email scan events, and notifications across all services. This cannot be undone."
    >
      <div className="space-y-4">
        {clearMutation.isPending ? <p role="status" className="text-sm font-medium text-blue-800">Clearing personal data...</p> : null}
        {errorMessage ? <div role="alert" className="rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">{errorMessage}</div> : null}
        <div className="flex items-center justify-end gap-3">
          <button type="button" disabled={clearMutation.isPending} onClick={() => onOpenChange(false)} className="rounded border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50">Cancel</button>
          <button type="button" disabled={clearMutation.isPending} onClick={() => clearMutation.mutate()} className="rounded bg-red-700 px-4 py-2 text-sm font-semibold text-white hover:bg-red-800 disabled:opacity-50">
            {errorMessage ? "Retry Clear All Data" : "Confirm Clear All Data"}
          </button>
        </div>
      </div>
    </Dialog>
  );
}

export function SettingsPage() {
  const [modalOpen, setModalOpen] = useState(false);
  const [clearedResult, setClearedResult] = useState<ClearAllResponse | null>(null);
  const [bundleStatus, setBundleStatus] = useState<string | null>(null);
  const [exportingBundle, setExportingBundle] = useState(false);
  const { isOnline } = useOfflineStatus();

  async function handleExportDebugBundle() {
    setExportingBundle(true);
    setBundleStatus(null);
    try {
      const isoUtc = new Date().toISOString();
      const payload = {
        exported_at_utc: isoUtc, exported_at_ist: formatIstDateTime(isoUtc), online: isOnline,
        feature_flags: FEATURE_FLAGS, recent_correlation_ids: getRecentCorrelationIds(),
        service_health: isOnline ? await fetchServiceHealth() : [],
      };
      const filename = `jobgers-ui-diagnostics-${isoUtc.replace(/[:.]/g, "-")}.json`;
      if (typeof URL.createObjectURL === "function") {
        const objectUrl = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" }));
        const link = document.createElement("a");
        link.href = objectUrl; link.download = filename;
        document.body.appendChild(link); link.click(); link.remove();
        URL.revokeObjectURL(objectUrl);
      }
      setBundleStatus(`Downloaded PII-free UI diagnostics snapshot (${filename}).`);
    } catch {
      setBundleStatus("Could not generate UI diagnostics snapshot.");
    } finally {
      setExportingBundle(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="border-b border-slate-200 pb-4">
        <h1 className="text-2xl font-bold text-slate-900">Workspace Settings</h1>
        <p className="mt-1 text-sm text-slate-600">Manage personal data privacy controls and export PII-free diagnostics.</p>
      </div>
      <section aria-labelledby="diagnostics-heading" className="rounded-lg border border-slate-200 bg-white p-6">
        <h2 id="diagnostics-heading" className="text-lg font-semibold text-slate-900">Diagnostics &amp; Support (PII-Free)</h2>
        <p className="mt-1 text-sm text-slate-600">Export a PII-free UI diagnostics snapshot (correlation IDs, feature flags, and readiness status — never includes resume text, emails, or credentials).</p>
        <button type="button" disabled={exportingBundle} onClick={() => void handleExportDebugBundle()} className="mt-4 rounded bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-60">
          {exportingBundle ? "Preparing Diagnostics..." : "Export Debug Bundle"}
        </button>
        <p className="mt-3 text-xs text-slate-700">
          For the full backend archive (scrubbed service logs, health probes, and metrics), run:{" "}
          <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-900">uv run python tools/debug_bundle.py</code>
        </p>
        {bundleStatus ? <p role="status" className="mt-3 text-sm font-medium text-emerald-900">{bundleStatus}</p> : null}
      </section>
      <section aria-labelledby="danger-zone-heading" className="rounded-lg border border-red-300 bg-white p-6">
        <h2 id="danger-zone-heading" className="text-lg font-semibold text-red-900">Personal Data Deletion</h2>
        <p className="mt-1 text-sm text-slate-700">Permanently wipe all personal records across every local Jobgers service within 5 seconds.</p>
        <button type="button" onClick={() => { setClearedResult(null); setModalOpen(true); }} className="mt-4 rounded bg-red-700 px-4 py-2 text-sm font-semibold text-white hover:bg-red-800">
          Clear All Personal Data
        </button>
        {clearedResult ? (
          <div role="status" className="mt-4 rounded border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-950">
            All personal data cleared across {clearedResult.cleared_services.length} services ({clearedResult.elapsed_ms} ms).
          </div>
        ) : null}
      </section>
      <ClearDataModal open={modalOpen} onOpenChange={setModalOpen} onCleared={(result) => setClearedResult(result)} />
    </div>
  );
}
