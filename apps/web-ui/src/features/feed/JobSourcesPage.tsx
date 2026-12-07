import { useState } from "react";
import { Badge, type BadgeVariant } from "../../shared/components";
import { formatIstDateTime } from "../../shared/formatters";
import {
  extractErrorMessage,
  useCreateSourceMutation,
  useDeleteSourceMutation,
  useSourcesQuery,
  useUpdateSourceMutation,
  type JobSource,
  type JobSourceStatus,
} from "./api";
import { SourceFormModal } from "./SourceFormModal";

const MAX_WATCHED_SOURCES = 50;

const STATUS_BADGE_VARIANT: Record<JobSourceStatus, BadgeVariant> = {
  Active: "success",
  Paused: "default",
  NeedsAttention: "error",
};

const QUICK_BOARD_PRESETS = [
  {
    source_type: "apify_linkedin" as const,
    company_name: "LinkedIn India",
    source_url: "https://www.linkedin.com/jobs/search/?location=India",
    label: "LinkedIn",
  },
  {
    source_type: "apify_naukri" as const,
    company_name: "Naukri India",
    source_url: "https://www.naukri.com/jobs-in-india",
    label: "Naukri",
  },
];

export function JobSourcesPage() {
  const sourcesQuery = useSourcesQuery();
  const createSource = useCreateSourceMutation();
  const updateSource = useUpdateSourceMutation();
  const deleteSource = useDeleteSourceMutation();

  const [modalOpen, setModalOpen] = useState(false);
  const [editingSource, setEditingSource] = useState<JobSource | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const sources = sourcesQuery.data?.items ?? [];
  const isAtLimit = sources.length >= MAX_WATCHED_SOURCES;

  function handleOpenAdd() {
    setEditingSource(null);
    setModalOpen(true);
  }

  function handleOpenEdit(source: JobSource) {
    setEditingSource(source);
    setModalOpen(true);
  }

  function handleTogglePause(source: JobSource) {
    setActionError(null);
    const nextStatus = source.status === "Paused" ? "Active" : "Paused";
    updateSource.mutate(
      { id: source.id, patch: { status: nextStatus } },
      {
        onError: (err) => setActionError(extractErrorMessage(err, "Unable to update source status.")),
      },
    );
  }

  function handleDelete(source: JobSource) {
    setActionError(null);
    deleteSource.mutate(source.id, {
      onError: (err) => setActionError(extractErrorMessage(err, "Unable to delete source.")),
    });
  }

  function handleQuickBoardToggle(preset: (typeof QUICK_BOARD_PRESETS)[number]) {
    setActionError(null);
    const existing = sources.find((s) => s.source_type === preset.source_type);
    if (existing) {
      handleTogglePause(existing);
      return;
    }
    if (isAtLimit) {
      setActionError("Maximum of 50 watched sources reached.");
      return;
    }
    createSource.mutate(
      {
        source_type: preset.source_type,
        company_name: preset.company_name,
        source_url: preset.source_url,
      },
      {
        onError: (err) => setActionError(extractErrorMessage(err, `Unable to enable ${preset.label}.`)),
      },
    );
  }

  return (
    <section aria-label="Watched job sources manager" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Watched Job Sources</h2>
          <p className="text-sm text-slate-600">
            {sources.length} / {MAX_WATCHED_SOURCES} watched sources (max 50). Pause or fix failing links without blocking active boards.
          </p>
        </div>

        <button
          type="button"
          disabled={isAtLimit}
          onClick={handleOpenAdd}
          className="rounded-md bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Add Source
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-4">
        <span className="text-sm font-medium text-slate-800">Quick Job Boards:</span>
        {QUICK_BOARD_PRESETS.map((preset) => {
          const existing = sources.find((s) => s.source_type === preset.source_type);
          const isActive = existing?.status === "Active";
          return (
            <button
              key={preset.source_type}
              type="button"
              aria-pressed={isActive}
              disabled={createSource.isPending || updateSource.isPending || (!existing && isAtLimit)}
              onClick={() => handleQuickBoardToggle(preset)}
              className={`rounded-md border px-3 py-1.5 text-xs font-semibold transition-colors ${
                isActive
                  ? "border-emerald-300 bg-emerald-50 text-emerald-900 hover:bg-emerald-100"
                  : "border-slate-300 bg-white text-slate-800 hover:bg-slate-100"
              } disabled:opacity-50`}
            >
              {isActive ? `${preset.label}: Enabled` : existing ? `Resume ${preset.label}` : `Enable ${preset.label}`}
            </button>
          );
        })}
      </div>

      {actionError ? (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-950">
          {actionError}
        </div>
      ) : null}

      {sourcesQuery.isLoading ? (
        <p role="status" className="text-sm text-slate-600">
          Loading watched sources...
        </p>
      ) : sourcesQuery.error ? (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-950">
          {extractErrorMessage(sourcesQuery.error, "Unable to load watched sources.")}
        </div>
      ) : sources.length === 0 ? (
        <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
          No watched job sources configured yet. Enable LinkedIn/Naukri above or click Add Source.
        </div>
      ) : (
        <ul className="space-y-3">
          {sources.map((src) => (
            <li key={src.id} className="rounded-lg border border-slate-200 bg-white p-4 shadow-xs">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-base font-semibold text-slate-900">{src.company_name}</h3>
                    <Badge variant={STATUS_BADGE_VARIANT[src.status]}>
                      {src.status === "NeedsAttention" ? "Needs Attention" : src.status}
                    </Badge>
                    <Badge variant="default">{src.source_type}</Badge>
                  </div>
                  <p className="truncate text-xs text-slate-600">{src.source_url}</p>
                  <p className="text-xs text-slate-500">
                    Last checked: {src.last_checked_at ? formatIstDateTime(src.last_checked_at) : "Never"}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    aria-label={`Edit ${src.company_name}`}
                    onClick={() => handleOpenEdit(src)}
                    className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100"
                  >
                    Edit
                  </button>
                  <button
                    type="button"
                    aria-label={`${src.status === "Paused" ? "Resume" : "Pause"} ${src.company_name}`}
                    disabled={updateSource.isPending}
                    onClick={() => handleTogglePause(src)}
                    className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
                  >
                    {src.status === "Paused" ? "Resume" : "Pause"}
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${src.company_name}`}
                    disabled={deleteSource.isPending}
                    onClick={() => handleDelete(src)}
                    className="rounded-md border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-800 hover:bg-red-50 disabled:opacity-50"
                  >
                    Delete
                  </button>
                </div>
              </div>

              {src.status === "NeedsAttention" ? (
                <div
                  role="alert"
                  className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950"
                >
                  <span>
                    <strong>Needs Attention:</strong>{" "}
                    {src.last_error || "This source URL failed during the last check. Edit the URL or pause it."}
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleOpenEdit(src)}
                      className="rounded border border-amber-400 bg-white px-2.5 py-1 font-semibold text-amber-950 hover:bg-amber-100"
                    >
                      Edit URL
                    </button>
                    <button
                      type="button"
                      onClick={() => handleTogglePause(src)}
                      className="rounded border border-amber-400 bg-white px-2.5 py-1 font-semibold text-amber-950 hover:bg-amber-100"
                    >
                      Pause Source
                    </button>
                  </div>
                </div>
              ) : null}
            </li>
          ))}
        </ul>
      )}

      <SourceFormModal open={modalOpen} onOpenChange={setModalOpen} source={editingSource} />
    </section>
  );
}
