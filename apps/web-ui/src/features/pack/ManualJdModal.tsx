import { useState, type FormEvent } from "react";
import { Dialog } from "../../shared/components";

export interface ManualJdModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  jobTitle?: string;
  companyName?: string;
  isSubmitting: boolean;
  errorMessage?: string | null;
  onSubmit: (manualJdText: string) => void;
}

export function ManualJdModal({
  open,
  onOpenChange,
  jobTitle,
  companyName,
  isSubmitting,
  errorMessage,
  onSubmit,
}: ManualJdModalProps) {
  const [jdText, setJdText] = useState("");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = jdText.trim();
    if (!trimmed || isSubmitting) {
      return;
    }
    onSubmit(trimmed);
  };

  const targetLabel =
    jobTitle && companyName ? `${jobTitle} at ${companyName}` : "this job listing";

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Job Description Unreadable — Paste Manually"
      description={`The automatic fetcher could not read the job description for ${targetLabel}. Paste the full job description below to generate a tailored application pack.`}
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label
            htmlFor="manual-jd-textarea"
            className="block text-sm font-medium text-slate-900"
          >
            Job Description Text
          </label>
          <textarea
            id="manual-jd-textarea"
            rows={8}
            maxLength={50000}
            value={jdText}
            onChange={(event) => setJdText(event.target.value)}
            placeholder="Paste the role responsibilities, requirements, and qualifications here..."
            className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-xs focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            required
          />
          <p className="mt-1 text-xs text-slate-600">{jdText.length} / 50,000 characters</p>
        </div>

        {errorMessage ? (
          <div
            role="alert"
            className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900"
          >
            {errorMessage}
          </div>
        ) : null}

        <div className="flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={() => onOpenChange(false)}
            disabled={isSubmitting}
            className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSubmitting || jdText.trim().length === 0}
            className="rounded-md bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isSubmitting ? "Generating Pack..." : "Generate with Pasted JD"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
