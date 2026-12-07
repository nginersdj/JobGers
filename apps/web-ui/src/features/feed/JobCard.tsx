import { Badge } from "../../shared/components";
import { formatInr, formatIstDateTime } from "../../shared/formatters";
import { navigate } from "../../shared/routes";
import type { JobListing } from "./api";

export interface JobCardProps {
  job: JobListing;
  sourceLabel?: string;
  mode?: "feed" | "approved";
  isPending?: boolean;
  onApprove?: (job: JobListing) => void;
  onSkip?: (job: JobListing) => void;
}

function formatSalaryRange(min?: number | null, max?: number | null): string | null {
  if (min != null && max != null) {
    return min === max ? `${formatInr(min)} / yr` : `${formatInr(min)} – ${formatInr(max)} / yr`;
  }
  if (min != null) return `From ${formatInr(min)} / yr`;
  if (max != null) return `Up to ${formatInr(max)} / yr`;
  return null;
}

export function JobCard({ job, sourceLabel, mode = "feed", isPending = false, onApprove, onSkip }: JobCardProps) {
  const salaryText = formatSalaryRange(job.salary_inr_min, job.salary_inr_max);
  const isRemoteIndia = job.location_india.toLowerCase().includes("remote");

  return (
    <article
      aria-label={`${job.title} at ${job.company}`}
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs transition-colors hover:border-slate-300"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-slate-900">{job.title}</h3>
            {sourceLabel ? <Badge variant="info">{sourceLabel}</Badge> : null}
            {isRemoteIndia ? (
              <Badge variant="success">{job.location_india}</Badge>
            ) : (
              <Badge variant="default">{job.location_india}</Badge>
            )}
          </div>
          <p className="text-sm font-medium text-slate-800">{job.company}</p>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600">
            {salaryText ? <span className="font-semibold text-emerald-900">{salaryText}</span> : null}
            <span>First seen: {formatIstDateTime(job.first_seen_at)}</span>
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <a
            href={job.job_url}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={`View ${job.title} posting`}
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100"
          >
            View Posting
          </a>

          {mode === "approved" ? (
            <a
              href={`/pack/${job.id}`}
              onClick={(e) => {
                e.preventDefault();
                navigate(`/pack/${job.id}`);
              }}
              className="rounded-md bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800"
            >
              Prepare Pack
            </a>
          ) : (
            <>
              <button
                type="button"
                disabled={isPending}
                onClick={() => onApprove?.(job)}
                className="rounded-md bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
              >
                Approve
              </button>
              <button
                type="button"
                disabled={isPending}
                onClick={() => onSkip?.(job)}
                className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
              >
                Skip
              </button>
            </>
          )}
        </div>
      </div>
    </article>
  );
}
