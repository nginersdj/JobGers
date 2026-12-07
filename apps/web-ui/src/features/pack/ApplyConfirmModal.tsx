import { useState, type FormEvent } from "react";
import { Dialog } from "../../shared/components";

export interface ApplyConfirmJobInfo {
  id: string;
  title: string;
  company: string;
  job_url: string;
}

export interface ApplyConfirmModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  job: ApplyConfirmJobInfo | null;
  packId: string | null;
  isSubmitting: boolean;
  errorMessage: string | null;
  onMarkApplied: (payload: { appliedAt: string | null; notes: string | null }) => void;
  onWithdrawSkip: () => void;
}

export function ApplyConfirmModal({
  open,
  onOpenChange,
  job,
  packId,
  isSubmitting,
  errorMessage,
  onMarkApplied,
  onWithdrawSkip,
}: ApplyConfirmModalProps) {
  const [appliedDate, setAppliedDate] = useState("");
  const [notes, setNotes] = useState("");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) {
      return;
    }
    const trimmedNotes = notes.trim();
    const appliedAtIso = appliedDate ? `${appliedDate}T12:00:00Z` : null;
    onMarkApplied({
      appliedAt: appliedAtIso,
      notes: trimmedNotes.length > 0 ? trimmedNotes : null,
    });
  };

  const roleLabel = job ? `${job.title} at ${job.company}` : "this role";

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Confirm Application Submission"
      description={`Open the external job posting for ${roleLabel}, submit your tailored pack manually, and then confirm below.`}
    >
      <div className="space-y-4">
        {job?.job_url ? (
          <div className="rounded-md border border-slate-200 bg-slate-50 p-3">
            <p className="text-xs font-medium text-slate-700">External Job Posting</p>
            <a
              href={job.job_url}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-1 inline-flex items-center text-sm font-semibold text-blue-700 underline hover:text-blue-900"
            >
              Open Job Posting in New Tab
            </a>
          </div>
        ) : null}

        {packId ? (
          <p className="text-xs text-slate-600">
            Linked Application Pack ID: <span className="font-mono">{packId}</span>
          </p>
        ) : null}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label
              htmlFor="apply-date-input"
              className="block text-sm font-medium text-slate-900"
            >
              Applied Date (Optional)
            </label>
            <input
              id="apply-date-input"
              type="date"
              value={appliedDate}
              onChange={(event) => setAppliedDate(event.target.value)}
              className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-xs focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            />
          </div>

          <div>
            <label
              htmlFor="apply-notes-input"
              className="block text-sm font-medium text-slate-900"
            >
              Notes (Optional)
            </label>
            <textarea
              id="apply-notes-input"
              rows={3}
              maxLength={5000}
              value={notes}
              onChange={(event) => setNotes(event.target.value)}
              placeholder="Referral contact, portal confirmation ID, or follow-up reminders..."
              className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-xs focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            />
          </div>

          {errorMessage ? (
            <div
              role="alert"
              className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900"
            >
              {errorMessage}
            </div>
          ) : null}

          <div className="flex flex-wrap items-center justify-end gap-3 pt-1">
            <button
              type="button"
              onClick={onWithdrawSkip}
              disabled={isSubmitting}
              className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Withdraw / Skip
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="rounded-md bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isSubmitting ? "Logging Application..." : "Mark as Applied"}
            </button>
          </div>
        </form>
      </div>
    </Dialog>
  );
}
