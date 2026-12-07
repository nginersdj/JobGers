import { useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Toast as RadixToast } from "radix-ui";
import { useOfflineStatus } from "../../shared/useOfflineStatus";
import {
  extractErrorMessage,
  feedQueryKeys,
  getActiveDiscoveryRunId,
  setActiveDiscoveryRunId,
  useDiscoveryRunQuery,
  useJobsQuery,
  useSourcesQuery,
  useTriggerFetchMutation,
  useUpdateJobStatusMutation,
  type JobListing,
} from "./api";
import { FetchProgressBanner } from "./FetchProgressBanner";
import { JobCard } from "./JobCard";

export interface DailyFeedPageProps {
  view?: "feed" | "approved";
}

type SortOption = "newest" | "oldest" | "salary_desc";

export function DailyFeedPage({ view = "feed" }: DailyFeedPageProps) {
  const queryClient = useQueryClient();
  const { isOffline } = useOfflineStatus();

  const [activeRunId, setActiveRunId] = useState<string | null>(() => getActiveDiscoveryRunId());
  const [bannerDismissed, setBannerDismissed] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [hiddenJobIds, setHiddenJobIds] = useState<Set<string>>(() => new Set());
  const [undoTarget, setUndoTarget] = useState<JobListing | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [companyFilter, setCompanyFilter] = useState("all");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [locationFilter, setLocationFilter] = useState("all");
  const [sortBy, setSortBy] = useState<SortOption>("newest");

  const targetStatus = view === "approved" ? "Approved" : "New";
  const jobsQuery = useJobsQuery({ status: targetStatus, limit: 100 });
  const sourcesQuery = useSourcesQuery();
  const triggerFetch = useTriggerFetchMutation();
  const runQuery = useDiscoveryRunQuery(activeRunId);
  const updateJobStatus = useUpdateJobStatusMutation();

  const lastCompletedRunRef = useRef<string | null>(null);

  useEffect(() => {
    const run = runQuery.data;
    if (!run) return;
    if (run.status === "completed" || run.status === "failed") {
      if (lastCompletedRunRef.current !== run.run_id) {
        lastCompletedRunRef.current = run.run_id;
        void queryClient.invalidateQueries({ queryKey: ["discovery", "jobs"] });
        void queryClient.invalidateQueries({ queryKey: feedQueryKeys.sources });
      }
      setActiveDiscoveryRunId(null);
    }
  }, [runQuery.data, queryClient]);

  const sourceMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const src of sourcesQuery.data?.items ?? []) {
      map.set(src.id, src.company_name);
    }
    return map;
  }, [sourcesQuery.data]);

  const rawJobs = useMemo(() => jobsQuery.data?.items ?? [], [jobsQuery.data]);
  const visibleBaseJobs = useMemo(
    () => rawJobs.filter((job) => !hiddenJobIds.has(job.id)),
    [rawJobs, hiddenJobIds],
  );

  const filterOptions = useMemo(() => {
    const companies = Array.from(new Set(visibleBaseJobs.map((j) => j.company))).sort();
    const locations = Array.from(new Set(visibleBaseJobs.map((j) => j.location_india))).sort();
    return { companies, locations };
  }, [visibleBaseJobs]);

  const filteredJobs = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const filtered = visibleBaseJobs.filter((job) => {
      if (companyFilter !== "all" && job.company !== companyFilter) return false;
      if (sourceFilter !== "all" && job.source_id !== sourceFilter) return false;
      if (locationFilter === "Remote (India)" && !job.location_india.toLowerCase().includes("remote")) return false;
      if (locationFilter !== "all" && locationFilter !== "Remote (India)" && job.location_india !== locationFilter) {
        return false;
      }
      if (
        q &&
        !job.title.toLowerCase().includes(q) &&
        !job.company.toLowerCase().includes(q) &&
        !job.location_india.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });

    return filtered.sort((a, b) => {
      if (sortBy === "oldest") {
        return new Date(a.first_seen_at).getTime() - new Date(b.first_seen_at).getTime();
      }
      if (sortBy === "salary_desc") {
        const salA = a.salary_inr_max ?? a.salary_inr_min ?? -1;
        const salB = b.salary_inr_max ?? b.salary_inr_min ?? -1;
        return salB - salA;
      }
      return new Date(b.first_seen_at).getTime() - new Date(a.first_seen_at).getTime();
    });
  }, [visibleBaseJobs, companyFilter, sourceFilter, locationFilter, searchQuery, sortBy]);

  const isRunActive = runQuery.data?.status === "running" || triggerFetch.isPending;

  function handleTriggerFetch() {
    if (isOffline || isRunActive) return;
    setFetchError(null);
    setBannerDismissed(false);
    lastCompletedRunRef.current = null;
    triggerFetch.mutate(undefined, {
      onSuccess: (res) => {
        setActiveRunId(res.run_id);
      },
      onError: (err) => {
        setFetchError(extractErrorMessage(err, "Could not start job fetch. Please retry."));
      },
    });
  }

  function handleTriage(job: JobListing, nextStatus: "Approved" | "Skipped") {
    setSaveError(null);
    setHiddenJobIds((prev) => new Set(prev).add(job.id));
    if (nextStatus === "Skipped") {
      setUndoTarget(job);
    }
    updateJobStatus.mutate(
      { id: job.id, patch: { status: nextStatus } },
      {
        onSuccess: async () => {
          await queryClient.invalidateQueries({ queryKey: ["discovery", "jobs"] });
          setHiddenJobIds((prev) => {
            const next = new Set(prev);
            next.delete(job.id);
            return next;
          });
        },
        onError: () => {
          setHiddenJobIds((prev) => {
            const next = new Set(prev);
            next.delete(job.id);
            return next;
          });
          if (nextStatus === "Skipped") {
            setUndoTarget((current) => (current?.id === job.id ? null : current));
          }
          setSaveError("Could not save your choice—please try again.");
        },
      },
    );
  }

  function handleUndoSkip() {
    if (!undoTarget) return;
    const target = undoTarget;
    setSaveError(null);
    setUndoTarget(null);
    setHiddenJobIds((prev) => {
      const next = new Set(prev);
      next.delete(target.id);
      return next;
    });
    updateJobStatus.mutate(
      { id: target.id, patch: { status: "New" } },
      {
        onError: () => {
          setSaveError("Could not save your choice—please try again.");
        },
      },
    );
  }

  const pollErrorMessage = runQuery.error
    ? extractErrorMessage(runQuery.error, "Connection lost while checking fetch progress.")
    : null;
  const combinedFetchError = fetchError ?? pollErrorMessage;
  const showLowMatchNotice =
    view === "feed" &&
    !jobsQuery.isLoading &&
    ((runQuery.data?.status === "completed" && runQuery.data.new_unique_count < 20) ||
      (visibleBaseJobs.length > 0 && visibleBaseJobs.length < 20));

  return (
    <section aria-label={view === "approved" ? "Approved jobs ready to prepare" : "Daily job feed"} className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">
            {view === "approved" ? "Approved — Ready to Prepare" : "Daily Job Feed"}
          </h2>
          <p className="text-sm text-slate-600">
            {view === "approved"
              ? "Review approved roles and open the Application Pack workspace."
              : "Review deduplicated India job matches and approve or skip each opening."}
          </p>
        </div>

        {view === "feed" ? (
          <button
            type="button"
            disabled={isOffline || isRunActive}
            onClick={handleTriggerFetch}
            className="rounded-md bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isRunActive ? "Fetching Jobs..." : "Fetch New Jobs"}
          </button>
        ) : null}
      </div>

      {view === "feed" && !bannerDismissed ? (
        <FetchProgressBanner
          run={runQuery.data ?? null}
          errorMessage={combinedFetchError}
          isOffline={isOffline}
          isRetrying={isRunActive}
          onRetry={handleTriggerFetch}
          onDismiss={() => {
            setBannerDismissed(true);
            setActiveRunId(null);
            setActiveDiscoveryRunId(null);
            setFetchError(null);
          }}
        />
      ) : null}

      {saveError ? (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm font-medium text-red-950">
          {saveError}
        </div>
      ) : null}

      {showLowMatchNotice ? (
        <div role="status" className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950">
          Fewer than 20 new matches found. Consider broadening your target titles in Setup or adding more watched job sources.
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-white p-3 md:grid-cols-5">
        <input
          type="search"
          aria-label="Search job listings"
          placeholder="Search title, company, city..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-900 focus:border-blue-600 focus:outline-none md:col-span-2"
        />
        <select
          aria-label="Filter by company"
          value={companyFilter}
          onChange={(e) => setCompanyFilter(e.target.value)}
          className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-800"
        >
          <option value="all">All companies</option>
          {filterOptions.companies.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by source"
          value={sourceFilter}
          onChange={(e) => setSourceFilter(e.target.value)}
          className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-800"
        >
          <option value="all">All sources</option>
          {(sourcesQuery.data?.items ?? []).map((src) => (
            <option key={src.id} value={src.id}>
              {src.company_name}
            </option>
          ))}
        </select>
        <div className="flex gap-2">
          <select
            aria-label="Filter by location"
            value={locationFilter}
            onChange={(e) => setLocationFilter(e.target.value)}
            className="w-1/2 rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-800"
          >
            <option value="all">All locations</option>
            <option value="Remote (India)">Remote (India)</option>
            {filterOptions.locations
              .filter((loc) => loc !== "Remote (India)")
              .map((loc) => (
                <option key={loc} value={loc}>
                  {loc}
                </option>
              ))}
          </select>
          <select
            aria-label="Sort job listings"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as SortOption)}
            className="w-1/2 rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-800"
          >
            <option value="newest">Newest</option>
            <option value="oldest">Oldest</option>
            <option value="salary_desc">Highest Salary</option>
          </select>
        </div>
      </div>

      {jobsQuery.isLoading ? (
        <p role="status" className="text-sm text-slate-600">
          Loading job listings...
        </p>
      ) : jobsQuery.error ? (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-950">
          {extractErrorMessage(jobsQuery.error, "Unable to load job listings.")}
        </div>
      ) : filteredJobs.length === 0 ? (
        <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
          {view === "approved"
            ? "No approved jobs yet. Approve listings from your Daily Feed to prepare application packs."
            : "No new job listings match your current filters. Click Fetch New Jobs to check your watched sources."}
        </div>
      ) : (
        <div className="space-y-3">
          {filteredJobs.map((job) => (
            <JobCard
              key={job.id}
              job={job}
              sourceLabel={job.source_id ? sourceMap.get(job.source_id) : undefined}
              mode={view}
              isPending={updateJobStatus.isPending}
              onApprove={(j) => handleTriage(j, "Approved")}
              onSkip={(j) => handleTriage(j, "Skipped")}
            />
          ))}
        </div>
      )}

      <RadixToast.Provider swipeDirection="right">
        <RadixToast.Root
          open={Boolean(undoTarget)}
          onOpenChange={(open) => {
            if (!open) setUndoTarget(null);
          }}
          className="flex items-center justify-between gap-4 rounded-lg border border-slate-300 bg-white p-4 text-slate-900 shadow-lg"
        >
          <div>
            <RadixToast.Title className="text-sm font-semibold">Skipped {undoTarget?.title}</RadixToast.Title>
            <RadixToast.Description className="text-xs text-slate-600">
              Removed from your active feed.
            </RadixToast.Description>
          </div>
          <RadixToast.Action asChild altText="Undo skip">
            <button
              type="button"
              onClick={handleUndoSkip}
              className="rounded-md bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800"
            >
              Undo
            </button>
          </RadixToast.Action>
        </RadixToast.Root>
        <RadixToast.Viewport className="fixed right-4 bottom-4 z-50 flex w-96 flex-col gap-2" />
      </RadixToast.Provider>
    </section>
  );
}
