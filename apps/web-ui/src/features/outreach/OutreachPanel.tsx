import { useState } from "react";
import { extractErrorMessage } from "../../shared/apiClient";
import { Badge } from "../../shared/components";
import { formatIstDateTime } from "../../shared/formatters";
import { useOfflineStatus } from "../../shared/useOfflineStatus";
import {
  useDeleteOutreachMutation,
  useDiscoverOutreachMutation,
  useTrackedApplicationOptionsQuery,
  useUpdateOutreachMutation,
  type OutreachDraft,
} from "./api";

export interface OutreachPanelProps {
  trackedApplicationId?: string | null;
  onSentMarked?: (draft: OutreachDraft) => void;
  onDiscarded?: (draftId: string) => void;
}

function resolveInitialApplicationId(propId?: string | null): string {
  if (propId) {
    return propId;
  }
  if (typeof window !== "undefined") {
    const param = new URLSearchParams(window.location.search).get("applicationId");
    if (param) {
      return param;
    }
  }
  return "";
}

export function OutreachPanel({
  trackedApplicationId,
  onSentMarked,
  onDiscarded,
}: OutreachPanelProps) {
  const { isOffline } = useOfflineStatus();

  const [prevTrackedAppId, setPrevTrackedAppId] = useState<string | null | undefined>(
    trackedApplicationId,
  );
  const [selectedAppId, setSelectedAppId] = useState<string>(() =>
    resolveInitialApplicationId(trackedApplicationId),
  );
  const [guidance, setGuidance] = useState("");
  const [draft, setDraft] = useState<OutreachDraft | null>(null);
  const [draftText, setDraftText] = useState("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [copiedMessage, setCopiedMessage] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const applicationsQuery = useTrackedApplicationOptionsQuery();
  const discoverMutation = useDiscoverOutreachMutation();
  const updateMutation = useUpdateOutreachMutation();
  const deleteMutation = useDeleteOutreachMutation();

  if (trackedApplicationId !== prevTrackedAppId) {
    setPrevTrackedAppId(trackedApplicationId);
    if (trackedApplicationId) {
      setSelectedAppId(trackedApplicationId);
    }
  }

  const applications = applicationsQuery.data?.items ?? [];
  const effectiveSelectedAppId =
    selectedAppId || (trackedApplicationId ?? "") || (applications[0]?.id ?? "");

  async function handleDiscover() {
    if (!effectiveSelectedAppId) {
      return;
    }
    setErrorMessage(null);
    setStatusMessage(null);
    setCopiedMessage(false);
    try {
      const trimmedGuidance = guidance.trim();
      const created = await discoverMutation.mutateAsync({
        tracked_application_id: effectiveSelectedAppId,
        ...(trimmedGuidance ? { guidance: trimmedGuidance } : {}),
      });
      setDraft(created);
      setDraftText(created.draft_message);
    } catch (err) {
      setErrorMessage(
        extractErrorMessage(err, "Failed to discover contacts and draft outreach."),
      );
    }
  }

  async function handleSaveEdit() {
    if (!draft) {
      return;
    }
    setErrorMessage(null);
    setStatusMessage(null);
    setCopiedMessage(false);
    try {
      const updated = await updateMutation.mutateAsync({
        id: draft.id,
        payload: {
          draft_message: draftText,
          mark_sent_manually: false,
        },
      });
      setDraft(updated);
      setDraftText(updated.draft_message);
      setStatusMessage("Draft edit saved.");
    } catch (err) {
      setErrorMessage(extractErrorMessage(err, "Failed to save outreach draft."));
    }
  }

  async function handleCopyMessage() {
    setErrorMessage(null);
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(draftText);
      }
      setCopiedMessage(true);
      setStatusMessage("Copied! Paste and send manually outside Jobgers.");
    } catch (err) {
      setCopiedMessage(false);
      setErrorMessage(extractErrorMessage(err, "Unable to copy message to clipboard."));
    }
  }

  async function handleMarkSent() {
    if (!draft) {
      return;
    }
    setErrorMessage(null);
    setStatusMessage(null);
    setCopiedMessage(false);
    try {
      const updated = await updateMutation.mutateAsync({
        id: draft.id,
        payload: {
          draft_message: draftText,
          mark_sent_manually: true,
        },
      });
      setDraft(updated);
      setDraftText(updated.draft_message);
      setStatusMessage("Outreach marked as sent manually and logged to your tracker.");
      onSentMarked?.(updated);
    } catch (err) {
      setErrorMessage(extractErrorMessage(err, "Failed to mark outreach as sent."));
    }
  }

  async function handleDiscard() {
    if (!draft) {
      return;
    }
    setErrorMessage(null);
    setStatusMessage(null);
    setCopiedMessage(false);
    const discardedId = draft.id;
    try {
      await deleteMutation.mutateAsync(discardedId);
      setDraft(null);
      setDraftText("");
      setStatusMessage("Draft discarded. Your tracked application was not modified.");
      onDiscarded?.(discardedId);
    } catch (err) {
      setErrorMessage(extractErrorMessage(err, "Failed to discard outreach draft."));
    }
  }

  const trimmedDraftLen = draftText.trim().length;
  const visibleContacts = draft ? draft.contacts.slice(0, 5) : [];

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Cold Outreach</h1>
        <p className="mt-1 text-sm text-slate-600">
          Look up publicly listed hiring manager contacts and prepare a truthful, manual-send-only
          outreach note for any tracked application.
        </p>
      </div>

      {isOffline ? (
        <div
          role="status"
          className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-2.5 text-xs font-medium text-amber-950"
        >
          Offline mode: public contact lookup and server updates are paused until you reconnect.
          Any draft currently open can still be edited and copied locally.
        </div>
      ) : null}

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm font-medium text-red-900"
        >
          {errorMessage}
        </div>
      ) : null}

      {statusMessage ? (
        <div
          role="status"
          className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-950"
        >
          {statusMessage}
        </div>
      ) : null}

      <section className="rounded-lg border border-slate-200 bg-white p-6">
        {applicationsQuery.isLoading ? (
          <p className="text-sm text-slate-600">Loading tracked applications...</p>
        ) : applicationsQuery.isError ? (
          <div
            role="alert"
            className="rounded-md border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900"
          >
            {extractErrorMessage(
              applicationsQuery.error,
              "Failed to load tracked applications.",
            )}
          </div>
        ) : applications.length === 0 && !trackedApplicationId ? (
          <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-6 text-center text-sm text-slate-700">
            No tracked applications found. Mark a job as Applied in the Tracker first.
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            <div className="flex flex-col gap-1.5">
              <label
                htmlFor="outreach-application-select"
                className="text-xs font-semibold text-slate-800"
              >
                Tracked Application
              </label>
              <select
                id="outreach-application-select"
                aria-label="Select tracked application"
                value={effectiveSelectedAppId}
                onChange={(e) => setSelectedAppId(e.target.value)}
                className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
              >
                {applications.map((app) => (
                  <option key={app.id} value={app.id}>
                    {app.company} — {app.role_title} ({app.status})
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-col gap-1.5">
              <label
                htmlFor="outreach-guidance-input"
                className="text-xs font-semibold text-slate-800"
              >
                Optional Tone or Angle
              </label>
              <input
                id="outreach-guidance-input"
                type="text"
                aria-label="Outreach guidance"
                maxLength={300}
                value={guidance}
                onChange={(e) => setGuidance(e.target.value)}
                placeholder="e.g. Highlight distributed systems reliability and payments experience"
                className="rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                disabled={isOffline || !effectiveSelectedAppId || discoverMutation.isPending}
                onClick={() => void handleDiscover()}
                className="rounded-md bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Find Hiring Manager & Draft Message
              </button>
              {discoverMutation.isPending ? (
                <span role="status" className="text-xs font-medium text-slate-600">
                  Searching public contacts and drafting message...
                </span>
              ) : null}
            </div>
          </div>
        )}
      </section>

      {draft ? (
        <div className="flex flex-col gap-6">
          <section className="rounded-lg border border-slate-200 bg-white p-6">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-lg font-semibold text-slate-900">Public Contacts</h2>
              <Badge variant={visibleContacts.length > 0 ? "info" : "warning"}>
                {visibleContacts.length} found
              </Badge>
            </div>

            {visibleContacts.length > 0 ? (
              <ul className="mt-4 divide-y divide-slate-200">
                {visibleContacts.map((contact) => (
                  <li
                    key={`${contact.name}-${contact.profile_url}`}
                    className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0"
                  >
                    <div>
                      <p className="text-sm font-semibold text-slate-900">{contact.name}</p>
                      <p className="text-xs text-slate-600">{contact.title}</p>
                    </div>
                    <a
                      href={contact.profile_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-blue-700 hover:bg-slate-50"
                    >
                      View Public Profile
                    </a>
                  </li>
                ))}
              </ul>
            ) : (
              <div
                role="status"
                className="mt-4 rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
              >
                No hiring manager contact was confirmed for this company. You can still customize
                and copy the role-tailored template below.
              </div>
            )}
          </section>

          <section className="rounded-lg border border-slate-200 bg-white p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label
                htmlFor="outreach-draft-textarea"
                className="text-lg font-semibold text-slate-900"
              >
                Outreach Draft Message
              </label>
              <div className="flex items-center gap-2">
                {copiedMessage ? <Badge variant="success">Copied!</Badge> : null}
                {draft.sent_manually_at ? (
                  <Badge variant="success">
                    Sent manually {formatIstDateTime(draft.sent_manually_at)}
                  </Badge>
                ) : (
                  <Badge variant="default">Manual send only</Badge>
                )}
              </div>
            </div>

            <textarea
              id="outreach-draft-textarea"
              aria-label="Outreach Draft Message"
              rows={6}
              maxLength={2000}
              value={draftText}
              onChange={(e) => {
                setDraftText(e.target.value);
                if (copiedMessage) {
                  setCopiedMessage(false);
                }
              }}
              className="mt-3 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
            />
            <p className="mt-1 text-xs text-slate-600">
              {trimmedDraftLen} / 2000 characters (minimum 10 characters). Copy and send manually
              outside Jobgers.
            </p>

            <div className="mt-4 flex flex-wrap items-center gap-3">
              <button
                type="button"
                disabled={trimmedDraftLen < 10 || isOffline || updateMutation.isPending}
                onClick={() => void handleSaveEdit()}
                className="rounded-md border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Save Edit
              </button>

              <button
                type="button"
                disabled={trimmedDraftLen === 0}
                onClick={() => void handleCopyMessage()}
                className="rounded-md border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Copy Message
              </button>

              <button
                type="button"
                disabled={trimmedDraftLen < 10 || isOffline || updateMutation.isPending}
                onClick={() => void handleMarkSent()}
                className="rounded-md bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Mark Outreach Sent
              </button>

              <button
                type="button"
                disabled={isOffline || deleteMutation.isPending}
                onClick={() => void handleDiscard()}
                className="rounded-md border border-red-300 bg-white px-3.5 py-2 text-xs font-semibold text-red-700 hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Discard
              </button>
            </div>
          </section>
        </div>
      ) : null}
    </div>
  );
}
