import { useState } from "react";
import { extractErrorMessage } from "../../shared/apiClient";
import { Badge, Drawer } from "../../shared/components";
import { formatIstDateTime } from "../../shared/formatters";
import {
  useResolveAmbiguousEmailMutation,
  type EmailScanEvent,
  type TrackedApplication,
} from "./api";

export interface AmbiguousEmailDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  events: EmailScanEvent[];
  applications: TrackedApplication[];
}

function getCandidateApplications(
  event: EmailScanEvent,
  applications: TrackedApplication[],
): TrackedApplication[] {
  if (event.candidate_app_ids && event.candidate_app_ids.length > 0) {
    const idSet = new Set(event.candidate_app_ids);
    const matched = applications.filter((app) => idSet.has(app.id));
    if (matched.length > 0) {
      return matched;
    }
  }

  if (event.candidate_company && event.candidate_company.trim()) {
    const needle = event.candidate_company.trim().toLowerCase();
    const matched = applications.filter((app) =>
      app.company.toLowerCase().includes(needle) || needle.includes(app.company.toLowerCase()),
    );
    if (matched.length > 0) {
      return matched;
    }
  }

  return applications;
}

export function AmbiguousEmailDrawer({
  open,
  onOpenChange,
  events,
  applications,
}: AmbiguousEmailDrawerProps) {
  const [selectedAppIds, setSelectedAppIds] = useState<Record<string, string>>({});
  const [actionError, setActionError] = useState<string | null>(null);

  const resolveMutation = useResolveAmbiguousEmailMutation();

  const needsReviewEvents = events.filter((ev) => ev.match_status === "NeedsReview");

  async function handleAssign(eventId: string) {
    const trackedAppId = selectedAppIds[eventId];
    if (!trackedAppId) {
      return;
    }
    setActionError(null);
    try {
      await resolveMutation.mutateAsync({
        id: eventId,
        payload: {
          action: "assign",
          tracked_application_id: trackedAppId,
        },
      });
    } catch (err) {
      setActionError(extractErrorMessage(err, "Failed to link email to application."));
    }
  }

  async function handleDismiss(eventId: string) {
    setActionError(null);
    try {
      await resolveMutation.mutateAsync({
        id: eventId,
        payload: {
          action: "dismiss",
        },
      });
    } catch (err) {
      setActionError(extractErrorMessage(err, "Failed to dismiss email."));
    }
  }

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title="Needs Your Review"
      description="Link ambiguous company emails to the exact role you applied for, or dismiss them."
    >
      <div className="flex flex-col gap-4 pb-6">
        {actionError ? (
          <div
            role="alert"
            className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-xs font-medium text-red-900"
          >
            {actionError}
          </div>
        ) : null}

        {needsReviewEvents.length === 0 ? (
          <p className="rounded-md border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">
            No ambiguous emails awaiting review.
          </p>
        ) : (
          needsReviewEvents.map((ev) => {
            const candidates = getCandidateApplications(ev, applications);
            const selectedId = selectedAppIds[ev.id] ?? "";
            const selectId = `ambiguous-role-${ev.id}`;

            return (
              <article
                key={ev.id}
                className="flex flex-col gap-3 rounded-lg border border-slate-200 bg-white p-4 shadow-xs"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="text-sm font-semibold text-slate-900">{ev.subject}</h3>
                    <p className="text-xs text-slate-600">From: {ev.sender}</p>
                    <p className="text-[11px] text-slate-500">
                      {formatIstDateTime(ev.received_at)}
                    </p>
                  </div>
                  {ev.detected_status ? (
                    <Badge variant="warning">{ev.detected_status}</Badge>
                  ) : null}
                </div>

                <p className="rounded bg-slate-50 p-2.5 text-xs text-slate-700">{ev.snippet}</p>

                <div className="flex flex-col gap-1">
                  <label htmlFor={selectId} className="text-xs font-semibold text-slate-800">
                    Select Target Role
                  </label>
                  <select
                    id={selectId}
                    aria-label={`Select role for ${ev.subject}`}
                    value={selectedId}
                    onChange={(e) =>
                      setSelectedAppIds((prev) => ({
                        ...prev,
                        [ev.id]: e.target.value,
                      }))
                    }
                    className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
                  >
                    <option value="">Choose an application...</option>
                    {candidates.map((app) => (
                      <option key={app.id} value={app.id}>
                        {`${app.company} — ${app.role_title}`}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex items-center justify-end gap-2">
                  <button
                    type="button"
                    disabled={resolveMutation.isPending}
                    onClick={() => void handleDismiss(ev.id)}
                    className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                  >
                    Dismiss
                  </button>
                  <button
                    type="button"
                    disabled={!selectedId || resolveMutation.isPending}
                    onClick={() => void handleAssign(ev.id)}
                    className="rounded-md bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
                  >
                    Link to Application
                  </button>
                </div>
              </article>
            );
          })
        )}
      </div>
    </Drawer>
  );
}
