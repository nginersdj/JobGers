import { useState, type FormEvent } from "react";
import { extractErrorMessage } from "../../shared/apiClient";
import { Dialog } from "../../shared/components";
import { useCreateApplicationMutation } from "./api";

export interface ManualApplicationModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

function toIsoDateTimeOrNull(dateValue: string): string | null {
  const trimmed = dateValue.trim();
  if (!trimmed) {
    return null;
  }
  const parsed = new Date(trimmed);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }
  return parsed.toISOString();
}

export function ManualApplicationModal({ open, onOpenChange }: ManualApplicationModalProps) {
  const [company, setCompany] = useState("");
  const [roleTitle, setRoleTitle] = useState("");
  const [jobUrl, setJobUrl] = useState("");
  const [appliedDate, setAppliedDate] = useState("");
  const [notes, setNotes] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const createMutation = useCreateApplicationMutation();

  function resetForm() {
    setCompany("");
    setRoleTitle("");
    setJobUrl("");
    setAppliedDate("");
    setNotes("");
    setFormError(null);
  }

  function handleOpenChange(nextOpen: boolean) {
    if (!nextOpen) {
      resetForm();
    }
    onOpenChange(nextOpen);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);

    const trimmedCompany = company.trim();
    const trimmedRole = roleTitle.trim();
    if (!trimmedCompany || !trimmedRole) {
      setFormError("Company and Role Title are required.");
      return;
    }

    try {
      await createMutation.mutateAsync({
        company: trimmedCompany,
        role_title: trimmedRole,
        job_url: jobUrl.trim() || null,
        applied_at: toIsoDateTimeOrNull(appliedDate),
        notes: notes.trim() || null,
      });
      resetForm();
      onOpenChange(false);
    } catch (err) {
      setFormError(extractErrorMessage(err, "Failed to log application."));
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={handleOpenChange}
      title="Log External Application"
      description="Record an application submitted outside Jobgers so it appears in your tracker."
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-4">
        {formError ? (
          <div
            role="alert"
            className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-xs font-medium text-red-900"
          >
            {formError}
          </div>
        ) : null}

        <div className="flex flex-col gap-1">
          <label htmlFor="manual-app-company" className="text-xs font-semibold text-slate-800">
            Company <span className="text-red-600">*</span>
          </label>
          <input
            id="manual-app-company"
            type="text"
            required
            maxLength={150}
            value={company}
            onChange={(e) => setCompany(e.target.value)}
            placeholder="e.g. Razorpay"
            className="rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="manual-app-role" className="text-xs font-semibold text-slate-800">
            Role Title <span className="text-red-600">*</span>
          </label>
          <input
            id="manual-app-role"
            type="text"
            required
            maxLength={200}
            value={roleTitle}
            onChange={(e) => setRoleTitle(e.target.value)}
            placeholder="e.g. Senior Backend Engineer"
            className="rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="manual-app-url" className="text-xs font-semibold text-slate-800">
            Job URL
          </label>
          <input
            id="manual-app-url"
            type="url"
            value={jobUrl}
            onChange={(e) => setJobUrl(e.target.value)}
            placeholder="https://careers.example.com/jobs/123"
            className="rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="manual-app-date" className="text-xs font-semibold text-slate-800">
            Applied Date
          </label>
          <input
            id="manual-app-date"
            type="date"
            value={appliedDate}
            onChange={(e) => setAppliedDate(e.target.value)}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="manual-app-notes" className="text-xs font-semibold text-slate-800">
            Notes
          </label>
          <textarea
            id="manual-app-notes"
            rows={3}
            maxLength={5000}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Referral details, recruiter contact, or interview notes..."
            className="rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
          />
        </div>

        <div className="flex items-center justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => handleOpenChange(false)}
            className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={createMutation.isPending}
            className="rounded-md bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
          >
            {createMutation.isPending ? "Saving..." : "Log Application"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
