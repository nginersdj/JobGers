import { useMemo, useState } from "react";
import { Badge } from "../../shared/components";
import { formatInr, formatIstDateTime } from "../../shared/formatters";
import { useJobsQuery, useUpdateJobStatusMutation, type JobListing } from "./api";

export function ArchiveView() {
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "Archived" | "Skipped">("all");
  const [restoreError, setRestoreError] = useState<string | null>(null);
  const [restoredIds, setRestoredIds] = useState<Set<string>>(() => new Set());

  const archivedQuery = useJobsQuery({ status: "Archived", limit: 100 });
  const skippedQuery = useJobsQuery({ status: "Skipped", limit: 100 });
  const updateJobStatus = useUpdateJobStatusMutation();

  const isLoading = archivedQuery.isLoading || skippedQuery.isLoading;
  const loadError = archivedQuery.error || skippedQuery.error;

  const combinedJobs = useMemo(() => {
    const archived = archivedQuery.data?.items ?? [];
    const skipped = skippedQuery.data?.items ?? [];
    const all = [...archived, ...skipped].filter((job) => !restoredIds.has(job.id));
    const q = searchQuery.trim().toLowerCase();

    return all
      .filter((job) => (statusFilter === "all" ? true : job.status === statusFilter))
      .filter((job) =>
        q
          ? job.title.toLowerCase().includes(q) ||
            job.company.toLowerCase().includes(q) ||
            job.location_india.toLowerCase().includes(q)
          : true,
      )
      .sort((a, b) => new Date(b.archived_at ?? b.first_seen_at).getTime() - new Date(a.archived_at ?? a.first_seen_at).getTime());
  }, [archivedQuery.data, skippedQuery.data, restoredIds, searchQuery, statusFilter]);

  function handleRestore(job: JobListing) {
    setRestoreError(null);
    setRestoredIds((prev) => new Set(prev).add(job.id));
    updateJobStatus.mutate(
      { id: job.id, patch: { status: "New" } },
      {
        onError: () => {
          setRestoredIds((prev) => {
            const next = new Set(prev);
            next.delete(job.id);
            return next;
          });
          setRestoreError("Could not save your choice—please try again.");
        },
      },
    );
  }

  return (
    <section aria-label="Archived and skipped jobs" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Archived &amp; Skipped</h2>
          <p className="text-sm text-slate-600">
            Jobs skipped during triage or auto-archived after 14 days can be searched and restored to your active feed.
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-3">
        <input
          type="search"
          aria-label="Search archived and skipped jobs"
          placeholder="Search by title, company, or location..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          className="min-w-64 flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
        />
        <select
          aria-label="Filter archived status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as "all" | "Archived" | "Skipped")}
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-800"
        >
          <option value="all">All (Archived &amp; Skipped)</option>
          <option value="Archived">Auto-Archived (14+ days)</option>
          <option value="Skipped">Skipped</option>
        </select>
      </div>

      {restoreError ? (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm font-medium text-red-950">
          {restoreError}
        </div>
      ) : null}

      {loadError ? (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-950">
          Unable to load archived jobs right now.
        </div>
      ) : null}

      {isLoading ? (
        <p role="status" className="text-sm text-slate-600">
          Loading archived and skipped jobs...
        </p>
      ) : combinedJobs.length === 0 ? (
        <div className="rounded-lg border border-slate-200 bg-white p-6 text-center text-sm text-slate-600">
          No archived or skipped jobs match your search.
        </div>
      ) : (
        <ul className="space-y-3">
          {combinedJobs.map((job) => (
            <li key={job.id} className="rounded-lg border border-slate-200 bg-white p-4 shadow-xs">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-base font-semibold text-slate-900">{job.title}</h3>
                    <Badge variant={job.status === "Archived" ? "warning" : "default"}>{job.status}</Badge>
                    <Badge variant="default">{job.location_india}</Badge>
                  </div>
                  <p className="text-sm font-medium text-slate-800">{job.company}</p>
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600">
                    {job.salary_inr_min != null ? <span>From {formatInr(job.salary_inr_min)} / yr</span> : null}
                    <span>First seen: {formatIstDateTime(job.first_seen_at)}</span>
                    {job.archived_at ? <span>Archived: {formatIstDateTime(job.archived_at)}</span> : null}
                    {typeof job.age_days === "number" ? <span>Age: {job.age_days} days</span> : null}
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <a
                    href={job.job_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100"
                  >
                    View Posting
                  </a>
                  <button
                    type="button"
                    aria-label={`Restore ${job.title} at ${job.company}`}
                    disabled={updateJobStatus.isPending}
                    onClick={() => handleRestore(job)}
                    className="rounded-md bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
                  >
                    Restore
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
