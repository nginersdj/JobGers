import { useState } from "react";
import { extractErrorMessage } from "../../shared/apiClient";
import { Badge, Dialog, Drawer } from "../../shared/components";
import { formatIstDateTime } from "../../shared/formatters";
import {
  APPLICATION_STATUSES,
  STATUS_BADGE_VARIANTS,
  downloadLinkedPackPdf,
  triggerBlobDownload,
  useDeleteApplicationMutation,
  useUpdateApplicationMutation,
  type ApplicationStatus,
  type TrackedApplication,
} from "./api";

export interface ApplicationDetailDrawerProps {
  application: TrackedApplication | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onDeleted?: (id: string) => void;
}

export function ApplicationDetailDrawer({
  application,
  open,
  onOpenChange,
  onDeleted,
}: ApplicationDetailDrawerProps) {
  const syncKey = open && application ? application.id : null;
  const [prevSyncKey, setPrevSyncKey] = useState<string | null>(syncKey);
  const [selectedStatus, setSelectedStatus] = useState<ApplicationStatus>(
    application?.status ?? "Applied",
  );
  const [notesDraft, setNotesDraft] = useState(application?.notes ?? "");
  const [statusError, setStatusError] = useState<string | null>(null);
  const [statusSavedMsg, setStatusSavedMsg] = useState<string | null>(null);
  const [notesSaveFailed, setNotesSaveFailed] = useState(false);
  const [notesErrorDetail, setNotesErrorDetail] = useState<string | null>(null);
  const [notesSavedMsg, setNotesSavedMsg] = useState<string | null>(null);
  const [pdfDownloading, setPdfDownloading] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const updateMutation = useUpdateApplicationMutation();
  const deleteMutation = useDeleteApplicationMutation();

  if (syncKey !== prevSyncKey) {
    setPrevSyncKey(syncKey);
    if (application && open) {
      setSelectedStatus(application.status);
      setNotesDraft(application.notes ?? "");
      setStatusError(null);
      setStatusSavedMsg(null);
      setNotesSaveFailed(false);
      setNotesErrorDetail(null);
      setNotesSavedMsg(null);
      setPdfError(null);
      setDeleteDialogOpen(false);
      setDeleteError(null);
    }
  }

  async function handleSaveStatus() {
    if (!application) {
      return;
    }
    setStatusError(null);
    setStatusSavedMsg(null);
    try {
      await updateMutation.mutateAsync({
        id: application.id,
        payload: {
          status: selectedStatus,
          manual_override: true,
        },
      });
      setStatusSavedMsg("Status updated.");
    } catch (err) {
      setStatusError(extractErrorMessage(err, "Failed to update status."));
    }
  }

  async function handleSaveNotes() {
    if (!application) {
      return;
    }
    setNotesSaveFailed(false);
    setNotesErrorDetail(null);
    setNotesSavedMsg(null);
    try {
      await updateMutation.mutateAsync({
        id: application.id,
        payload: {
          notes: notesDraft,
        },
      });
      setNotesSavedMsg("Notes saved.");
    } catch (err) {
      setNotesSaveFailed(true);
      setNotesErrorDetail(extractErrorMessage(err, "Failed to save notes."));
    }
  }

  async function handleDownloadPackPdf() {
    if (!application?.application_pack_id) {
      return;
    }
    setPdfDownloading(true);
    setPdfError(null);
    try {
      const blob = await downloadLinkedPackPdf(application.application_pack_id);
      const safeCompany = application.company.replace(/[^a-z0-9-_]+/gi, "-").toLowerCase();
      triggerBlobDownload(blob, `${safeCompany}-tailored-resume.pdf`);
    } catch (err) {
      setPdfError(extractErrorMessage(err, "Failed to download tailored pack PDF."));
    } finally {
      setPdfDownloading(false);
    }
  }

  async function handleConfirmDelete() {
    if (!application) {
      return;
    }
    setDeleteError(null);
    try {
      await deleteMutation.mutateAsync(application.id);
      setDeleteDialogOpen(false);
      onOpenChange(false);
      onDeleted?.(application.id);
    } catch (err) {
      setDeleteError(extractErrorMessage(err, "Failed to delete application."));
    }
  }

  const chronologicalTimeline = application
    ? [...application.timeline].sort(
        (a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime(),
      )
    : [];

  return (
    <>
      <Drawer
        open={open && Boolean(application)}
        onOpenChange={onOpenChange}
        title={application ? `${application.company} — ${application.role_title}` : "Application Details"}
        description={application ? `Applied ${formatIstDateTime(application.applied_at)}` : undefined}
      >
        {application ? (
          <div className="flex flex-col gap-6 pb-6">
            <section className="flex flex-col gap-2 rounded-lg border border-slate-200 bg-slate-50 p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="text-base font-semibold text-slate-900">{application.company}</h3>
                  <p className="text-sm font-medium text-slate-700">{application.role_title}</p>
                </div>
                <Badge variant={STATUS_BADGE_VARIANTS[application.status]}>
                  {application.status}
                </Badge>
              </div>
              <p className="text-xs text-slate-600">
                Applied: {formatIstDateTime(application.applied_at)}
              </p>
              {application.job_url ? (
                <a
                  href={application.job_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-xs font-medium text-blue-700 underline hover:text-blue-900"
                >
                  View Job Posting
                </a>
              ) : null}
              {application.application_pack_id ? (
                <div className="mt-2 flex flex-col gap-1">
                  <button
                    type="button"
                    disabled={pdfDownloading}
                    onClick={() => void handleDownloadPackPdf()}
                    className="w-fit rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50"
                  >
                    {pdfDownloading ? "Downloading PDF..." : "Download Tailored Pack PDF"}
                  </button>
                  {pdfError ? (
                    <p role="alert" className="text-xs text-red-700">
                      {pdfError}
                    </p>
                  ) : null}
                </div>
              ) : null}
            </section>

            <section className="flex flex-col gap-2">
              <label
                htmlFor="detail-status-select"
                className="text-xs font-semibold uppercase tracking-wide text-slate-700"
              >
                Manual Status Override
              </label>
              <div className="flex items-center gap-2">
                <select
                  id="detail-status-select"
                  aria-label="Application status"
                  value={selectedStatus}
                  onChange={(e) => setSelectedStatus(e.target.value as ApplicationStatus)}
                  className="flex-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
                >
                  {APPLICATION_STATUSES.map((statusOption) => (
                    <option key={statusOption} value={statusOption}>
                      {statusOption}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  disabled={updateMutation.isPending}
                  onClick={() => void handleSaveStatus()}
                  className="rounded-md bg-blue-700 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
                >
                  Save Status
                </button>
              </div>
              {statusError ? (
                <p role="alert" className="text-xs text-red-700">
                  {statusError}
                </p>
              ) : null}
              {statusSavedMsg ? (
                <p role="status" className="text-xs text-emerald-700">
                  {statusSavedMsg}
                </p>
              ) : null}
            </section>

            <section className="flex flex-col gap-2">
              <label
                htmlFor="detail-notes-textarea"
                className="text-xs font-semibold uppercase tracking-wide text-slate-700"
              >
                Notes
              </label>
              <textarea
                id="detail-notes-textarea"
                rows={4}
                maxLength={5000}
                value={notesDraft}
                onChange={(e) => setNotesDraft(e.target.value)}
                placeholder="Add recruiter contacts, interview feedback, or follow-up reminders..."
                className="rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
              />
              <div className="flex items-center justify-between gap-2">
                <button
                  type="button"
                  disabled={updateMutation.isPending}
                  onClick={() => void handleSaveNotes()}
                  className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  Save Notes
                </button>
                {notesSavedMsg ? (
                  <span role="status" className="text-xs font-medium text-emerald-700">
                    {notesSavedMsg}
                  </span>
                ) : null}
              </div>
              {notesSaveFailed ? (
                <div
                  role="alert"
                  className="flex items-center justify-between gap-2 rounded-md border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-900"
                >
                  <div>
                    <p className="font-semibold">Save failed—click Retry.</p>
                    {notesErrorDetail ? <p className="text-red-800">{notesErrorDetail}</p> : null}
                  </div>
                  <button
                    type="button"
                    disabled={updateMutation.isPending}
                    onClick={() => void handleSaveNotes()}
                    className="rounded border border-red-400 bg-white px-2.5 py-1 text-xs font-semibold text-red-900 hover:bg-red-100"
                  >
                    Retry
                  </button>
                </div>
              ) : null}
            </section>

            <section className="flex flex-col gap-2">
              <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                Timeline
              </h4>
              {chronologicalTimeline.length === 0 ? (
                <p className="text-xs text-slate-500">No timeline events recorded yet.</p>
              ) : (
                <ol className="flex flex-col gap-2 border-l-2 border-slate-200 pl-3">
                  {chronologicalTimeline.map((entry, idx) => (
                    <li key={`${entry.timestamp}-${entry.event}-${idx}`} className="text-xs">
                      <p className="font-semibold text-slate-900">{entry.event}</p>
                      <p className="text-slate-700">{entry.detail}</p>
                      <p className="text-[11px] text-slate-500">
                        {formatIstDateTime(entry.timestamp)}
                      </p>
                    </li>
                  ))}
                </ol>
              )}
            </section>

            <section className="border-t border-slate-200 pt-4">
              <button
                type="button"
                onClick={() => {
                  setDeleteError(null);
                  setDeleteDialogOpen(true);
                }}
                className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-xs font-semibold text-red-800 hover:bg-red-100"
              >
                Delete Application
              </button>
            </section>
          </div>
        ) : null}
      </Drawer>

      <Dialog
        open={deleteDialogOpen}
        onOpenChange={setDeleteDialogOpen}
        title="Delete Tracked Application?"
        description={
          application
            ? `This will permanently remove ${application.company} — ${application.role_title} and its timeline from your tracker.`
            : undefined
        }
      >
        <div className="flex flex-col gap-4">
          {deleteError ? (
            <p role="alert" className="text-xs font-medium text-red-700">
              {deleteError}
            </p>
          ) : null}
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => setDeleteDialogOpen(false)}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={deleteMutation.isPending}
              onClick={() => void handleConfirmDelete()}
              className="rounded-md bg-red-700 px-3 py-1.5 text-sm font-semibold text-white hover:bg-red-800 disabled:opacity-50"
            >
              {deleteMutation.isPending ? "Deleting..." : "Confirm Delete"}
            </button>
          </div>
        </div>
      </Dialog>
    </>
  );
}
