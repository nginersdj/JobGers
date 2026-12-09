import { extractErrorMessage } from "../../shared/apiClient";
import { Badge } from "../../shared/components";
import { formatIstDateTime } from "../../shared/formatters";
import { navigate } from "../../shared/routes";
import { useInsightsQuery } from "./api";

const TRACKED_STATUSES = [
  "Applied",
  "UnderReview",
  "Interview",
  "Offer",
  "Rejected",
  "Withdrawn",
] as const;

function computeRatePct(count: number, total: number): string {
  if (total <= 0) {
    return "0.0%";
  }
  return `${((count / total) * 100).toFixed(1)}%`;
}

export function InsightsPage() {
  const insightsQuery = useInsightsQuery();
  const data = insightsQuery.data;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Insights & Follow-Ups
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Review application response trends and identify roles with no update in 14+ days.
        </p>
      </div>

      {insightsQuery.isLoading ? (
        <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
          Loading insights...
        </div>
      ) : insightsQuery.isError ? (
        <div
          role="alert"
          className="rounded-lg border border-red-300 bg-red-50 p-4 text-sm font-medium text-red-900"
        >
          {extractErrorMessage(insightsQuery.error, "Failed to load insights.")}
        </div>
      ) : data ? (
        <>
          {!data.min_threshold_met ? (
            <section
              role="status"
              className="rounded-lg border border-blue-200 bg-blue-50 p-6 text-slate-900"
            >
              <h2 className="text-base font-semibold text-slate-900">
                Track at least 5 applications to see response trends here.
              </h2>
              <p className="mt-2 text-sm text-slate-700">
                You currently have {data.total_applications} tracked application(s). Log{" "}
                {Math.max(1, 5 - data.total_applications)} more application(s) to unlock response
                trend percentages.
              </p>
            </section>
          ) : (
            <div className="flex flex-col gap-6">
              <section
                aria-label="Response trend summary"
                className="grid grid-cols-4 gap-4"
              >
                <div className="rounded-lg border border-slate-200 bg-white p-5">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                    Total Tracked
                  </p>
                  <p className="mt-2 text-2xl font-bold text-slate-900">
                    {data.total_applications}
                  </p>
                </div>

                <div className="rounded-lg border border-slate-200 bg-white p-5">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                    Overall Response Rate
                  </p>
                  <p className="mt-2 text-2xl font-bold text-blue-700">
                    {data.response_rate_pct.toFixed(1)}%
                  </p>
                </div>

                <div className="rounded-lg border border-slate-200 bg-white p-5">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                    Interview Rate
                  </p>
                  <p className="mt-2 text-2xl font-bold text-emerald-700">
                    {computeRatePct(data.by_status["Interview"] ?? 0, data.total_applications)}
                  </p>
                </div>

                <div className="rounded-lg border border-slate-200 bg-white p-5">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                    Rejection Rate
                  </p>
                  <p className="mt-2 text-2xl font-bold text-slate-900">
                    {computeRatePct(data.by_status["Rejected"] ?? 0, data.total_applications)}
                  </p>
                </div>
              </section>

              <section className="rounded-lg border border-slate-200 bg-white p-6">
                <h2 className="text-lg font-semibold text-slate-900">Status Counts</h2>
                <div className="mt-4 grid grid-cols-3 gap-3">
                  {TRACKED_STATUSES.map((status) => (
                    <div
                      key={status}
                      className="flex items-center justify-between rounded-md border border-slate-200 bg-slate-50 px-4 py-3"
                    >
                      <span className="text-sm font-medium text-slate-800">{status}</span>
                      <Badge variant="default">{data.by_status[status] ?? 0}</Badge>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          )}

          <section className="rounded-lg border border-slate-200 bg-white p-6">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-lg font-semibold text-slate-900">
                14-Day Silent Applications
              </h2>
              <Badge variant={data.silent_applications.length > 0 ? "warning" : "default"}>
                {data.silent_applications.length}
              </Badge>
            </div>

            {data.silent_applications.length === 0 ? (
              <p className="mt-4 text-sm text-slate-600">
                No applications have been silent for 14+ days.
              </p>
            ) : (
              <ul className="mt-4 divide-y divide-slate-200">
                {data.silent_applications.map((item) => (
                  <li
                    key={item.id}
                    className="flex flex-wrap items-center justify-between gap-4 py-4 first:pt-0 last:pb-0"
                  >
                    <div>
                      <p className="text-sm font-semibold text-slate-900">
                        {item.company} — {item.role_title}
                      </p>
                      <p className="mt-1 text-xs text-slate-600">
                        Applied: {formatIstDateTime(item.applied_at)} · Last update:{" "}
                        {formatIstDateTime(item.last_status_change_at)}
                      </p>
                    </div>
                    <div className="flex items-center gap-3">
                      <Badge variant="warning">{item.days_since_update} days silent</Badge>
                      <button
                        type="button"
                        onClick={() =>
                          navigate(`/outreach?applicationId=${encodeURIComponent(item.id)}`)
                        }
                        className="rounded-md bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800"
                      >
                        Draft Cold Outreach
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
