import { useState, type FormEvent } from "react";
import { ApiError } from "../../shared/apiClient";
import { Dialog } from "../../shared/components";
import {
  extractErrorMessage,
  JobSourceCreateSchema,
  JobSourceTypeSchema,
  useCreateSourceMutation,
  useUpdateSourceMutation,
  type JobSource,
  type JobSourceType,
} from "./api";

export interface SourceFormModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  source?: JobSource | null;
}

const SOURCE_TYPE_LABELS: Record<JobSourceType, string> = {
  apify_linkedin: "LinkedIn (Apify)",
  apify_naukri: "Naukri (Apify)",
  greenhouse: "Greenhouse ATS",
  lever: "Lever ATS",
  ashby: "Ashby ATS",
  career_page: "Company Career Page",
};

function formatServerSourceError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.errorCode === "UNREACHABLE_SOURCE_URL") {
      return `Needs Attention: Source URL is unreachable (${err.detail}).`;
    }
    if (err.errorCode === "DUPLICATE_SOURCE_URL") {
      return "This source URL is already in your watched list.";
    }
    if (err.errorCode === "MAX_SOURCES_EXCEEDED") {
      return "Maximum of 50 watched sources reached. Pause or delete an existing source first.";
    }
  }
  return extractErrorMessage(err, "Unable to save source. Please check the URL and try again.");
}

function SourceFormBody({
  source,
  onClose,
}: {
  source: JobSource | null;
  onClose: () => void;
}) {
  const isEditing = Boolean(source);
  const [sourceType, setSourceType] = useState<JobSourceType>(source?.source_type ?? "career_page");
  const [companyName, setCompanyName] = useState(source?.company_name ?? "");
  const [sourceUrl, setSourceUrl] = useState(source?.source_url ?? "");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const createMutation = useCreateSourceMutation();
  const updateMutation = useUpdateSourceMutation();
  const isSubmitting = createMutation.isPending || updateMutation.isPending;

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setErrorMsg(null);

    const trimmedName = companyName.trim();
    const trimmedUrl = sourceUrl.trim();
    const parsed = JobSourceCreateSchema.safeParse({
      source_type: sourceType,
      company_name: trimmedName,
      source_url: trimmedUrl,
    });

    if (!parsed.success) {
      setErrorMsg(parsed.error.issues[0]?.message ?? "Please enter a valid company name and http(s) URL.");
      return;
    }

    try {
      const urlObj = new URL(trimmedUrl);
      if (urlObj.protocol !== "http:" && urlObj.protocol !== "https:") {
        setErrorMsg("Source URL must start with http:// or https://.");
        return;
      }
    } catch {
      setErrorMsg("Please enter a valid source URL.");
      return;
    }

    if (source) {
      updateMutation.mutate(
        {
          id: source.id,
          patch: {
            company_name: trimmedName,
            source_url: trimmedUrl,
            ...(source.status === "NeedsAttention" ? { status: "Active" } : {}),
          },
        },
        {
          onSuccess: onClose,
          onError: (err) => setErrorMsg(formatServerSourceError(err)),
        },
      );
      return;
    }

    createMutation.mutate(parsed.data, {
      onSuccess: onClose,
      onError: (err) => setErrorMsg(formatServerSourceError(err)),
    });
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      {errorMsg ? (
        <div role="alert" className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-950">
          {errorMsg}
        </div>
      ) : null}

      <div>
        <label htmlFor="source-type-select" className="block text-sm font-medium text-slate-800">
          Source Type
        </label>
        <select
          id="source-type-select"
          disabled={isEditing}
          value={sourceType}
          onChange={(e) => setSourceType(JobSourceTypeSchema.parse(e.target.value))}
          className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 disabled:bg-slate-100"
        >
          {JobSourceTypeSchema.options.map((opt) => (
            <option key={opt} value={opt}>
              {SOURCE_TYPE_LABELS[opt]}
            </option>
          ))}
        </select>
      </div>

      <div>
        <label htmlFor="source-company-input" className="block text-sm font-medium text-slate-800">
          Company or Board Name
        </label>
        <input
          id="source-company-input"
          type="text"
          required
          maxLength={120}
          value={companyName}
          onChange={(e) => setCompanyName(e.target.value)}
          placeholder="e.g., Razorpay"
          className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900"
        />
      </div>

      <div>
        <label htmlFor="source-url-input" className="block text-sm font-medium text-slate-800">
          Source URL
        </label>
        <input
          id="source-url-input"
          type="url"
          required
          value={sourceUrl}
          onChange={(e) => setSourceUrl(e.target.value)}
          placeholder="https://boards.greenhouse.io/razorpay"
          className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900"
        />
      </div>

      <div className="flex justify-end gap-2 pt-2">
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-100"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={isSubmitting}
          className="rounded-md bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
        >
          {isSubmitting ? "Saving..." : isEditing ? "Save Changes" : "Save Source"}
        </button>
      </div>
    </form>
  );
}

export function SourceFormModal({ open, onOpenChange, source = null }: SourceFormModalProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={source ? "Edit Job Source" : "Add Job Source"}
      description="Monitor a company career page, ATS board, or job portal (up to 50 sources)."
    >
      {open ? <SourceFormBody key={source?.id ?? "new"} source={source} onClose={() => onOpenChange(false)} /> : null}
    </Dialog>
  );
}
