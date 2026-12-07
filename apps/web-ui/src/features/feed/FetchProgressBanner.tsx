import { Badge, type BadgeVariant } from "../../shared/components";
import type { DiscoveryRunStatus, DiscoverySourceProgress } from "./api";

export interface FetchProgressBannerProps {
  run: DiscoveryRunStatus | null;
  errorMessage?: string | null;
  isOffline: boolean;
  isRetrying?: boolean;
  onRetry: () => void;
  onDismiss?: () => void;
}

const SOURCE_STATE_VARIANTS: Record<DiscoverySourceProgress["state"], BadgeVariant> = {
  pending: "default",
  running: "info",
  completed: "success",
  failed: "error",
};

export function FetchProgressBanner({
  run,
  errorMessage,
  isOffline,
  isRetrying = false,
  onRetry,
  onDismiss,
}: FetchProgressBannerProps) {
  if (!run && !errorMessage) return null;

  const failedSources = run?.sources.filter((s) => s.state === "failed") ?? [];
  const hasPartialFailure =
    Boolean(errorMessage) ||
    run?.status === "failed" ||
    (run?.partial_errors.length ?? 0) > 0 ||
    failedSources.length > 0;

  const failedNames = failedSources.map((s) => s.company_name);
  const completedCount = run?.sources.filter((s) => s.state === "completed").length ?? 0;
  const totalCount = run?.sources.length ?? 0;

  return (
    <section aria-label="Discovery fetch progress" className="space-y-3">
      {hasPartialFailure ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-950"
        >
          <div className="space-y-1">
            <p className="font-semibold">
              {errorMessage
                ? errorMessage
                : failedNames.length > 0
                  ? `Fetch encountered errors on: ${failedNames.join(", ")}.`
                  : "Discovery fetch did not complete cleanly."}
            </p>
            <p className="text-xs text-red-900">
              Already-collected job listings have been preserved.
              {run && run.partial_errors.length > 0 ? ` Details: ${run.partial_errors.join("; ")}` : ""}
            </p>
          </div>
          <button
            type="button"
            disabled={isOffline || isRetrying}
            onClick={onRetry}
            className="rounded-md bg-red-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-900 disabled:opacity-50"
          >
            Retry Fetch
          </button>
        </div>
      ) : null}

      {run ? (
        <div
          role="status"
          aria-live="polite"
          className="rounded-lg border border-slate-200 bg-white p-4 shadow-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold text-slate-900">
                {run.status === "running"
                  ? `Checking sources (${completedCount}/${totalCount})...`
                  : run.status === "completed"
                    ? `Fetch completed: ${run.new_unique_count} new unique matches found.`
                    : `Fetch finished with errors (${run.new_unique_count} new matches preserved).`}
              </span>
              <Badge variant={run.status === "running" ? "info" : run.status === "completed" ? "success" : "error"}>
                {run.status}
              </Badge>
            </div>
            {run.status !== "running" && onDismiss ? (
              <button
                type="button"
                onClick={onDismiss}
                className="rounded px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100"
              >
                Dismiss
              </button>
            ) : null}
          </div>

          {run.sources.length > 0 ? (
            <ul className="mt-3 flex flex-wrap gap-2" aria-label="Per-source fetch status">
              {run.sources.map((src) => (
                <li key={src.source_id} className="flex items-center gap-1.5 rounded border border-slate-200 px-2.5 py-1 text-xs">
                  <span className="font-medium text-slate-800">{src.company_name}</span>
                  <Badge variant={SOURCE_STATE_VARIANTS[src.state]}>{src.state}</Badge>
                  <span className="text-slate-600">({src.found_count})</span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
