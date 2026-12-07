import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import {
  ApiError,
  CORRELATION_HEADER,
  EmailConnectionSchema,
  ProblemDetailsSchema,
  SESSION_HEADER,
  apiRequest,
  generateCorrelationId,
  getSessionToken,
  type EmailConnection,
} from "../../shared/apiClient";

export type { EmailConnection };
export { EmailConnectionSchema };

export const ApplicationStatusSchema = z.enum([
  "Applied",
  "UnderReview",
  "Interview",
  "Offer",
  "Rejected",
  "Withdrawn",
]);
export type ApplicationStatus = z.infer<typeof ApplicationStatusSchema>;

export const APPLICATION_STATUSES: readonly ApplicationStatus[] = ApplicationStatusSchema.options;

export const STATUS_BADGE_VARIANTS: Record<
  ApplicationStatus,
  "default" | "success" | "warning" | "error" | "info"
> = {
  Applied: "info",
  UnderReview: "warning",
  Interview: "info",
  Offer: "success",
  Rejected: "error",
  Withdrawn: "default",
};

export const TimelineEntrySchema = z.object({
  timestamp: z.string(),
  event: z.string(),
  detail: z.string(),
});
export type TimelineEntry = z.infer<typeof TimelineEntrySchema>;

export const TrackedApplicationSchema = z.object({
  id: z.string(),
  job_listing_id: z.string().nullable().optional(),
  application_pack_id: z.string().nullable().optional(),
  company: z.string(),
  role_title: z.string(),
  job_url: z.string().nullable().optional(),
  applied_at: z.string(),
  status: ApplicationStatusSchema,
  notes: z.string().nullable().optional(),
  timeline: z.array(TimelineEntrySchema),
  last_status_change_at: z.string(),
  days_since_update: z.number().int().min(0).optional(),
});
export type TrackedApplication = z.infer<typeof TrackedApplicationSchema>;

export const ApplicationListResponseSchema = z.object({
  items: z.array(TrackedApplicationSchema),
  next_cursor: z.string().nullable(),
});
export type ApplicationListResponse = z.infer<typeof ApplicationListResponseSchema>;

export const ApplicationCreateSchema = z.object({
  job_listing_id: z.string().nullable().optional(),
  application_pack_id: z.string().nullable().optional(),
  company: z.string().min(1).max(150),
  role_title: z.string().min(1).max(200),
  job_url: z.string().nullable().optional(),
  applied_at: z.string().nullable().optional(),
  notes: z.string().max(5000).nullable().optional(),
});
export type ApplicationCreate = z.infer<typeof ApplicationCreateSchema>;

export const ApplicationPatchSchema = z.object({
  status: ApplicationStatusSchema.optional(),
  notes: z.string().max(5000).nullable().optional(),
  applied_at: z.string().nullable().optional(),
  manual_override: z.boolean().optional(),
});
export type ApplicationPatch = z.infer<typeof ApplicationPatchSchema>;

export const DeleteResponseSchema = z.object({
  deleted: z.boolean(),
});
export type DeleteResponse = z.infer<typeof DeleteResponseSchema>;

export const ExportFormatSchema = z.enum(["xlsx", "csv"]);
export type ExportFormat = z.infer<typeof ExportFormatSchema>;

export const EmailCheckSummarySchema = z.object({
  auto_updated: z.number().int().min(0),
  ambiguous_flagged: z.number().int().min(0),
  ignored: z.number().int().min(0),
});
export type EmailCheckSummary = z.infer<typeof EmailCheckSummarySchema>;

export const DetectedStatusSchema = z.enum([
  "UnderReview",
  "Interview",
  "Offer",
  "Rejected",
]);
export type DetectedStatus = z.infer<typeof DetectedStatusSchema>;

export const EmailMatchStatusSchema = z.enum([
  "Ignored",
  "AutoMatched",
  "NeedsReview",
  "ManuallyAssigned",
  "Dismissed",
]);
export type EmailMatchStatus = z.infer<typeof EmailMatchStatusSchema>;

export const EmailScanEventSchema = z.object({
  id: z.string(),
  provider_message_id: z.string(),
  sender: z.string(),
  subject: z.string(),
  received_at: z.string(),
  snippet: z.string(),
  detected_status: DetectedStatusSchema.nullable().optional(),
  confidence_score: z.number().min(0).max(1),
  match_status: EmailMatchStatusSchema,
  matched_application_id: z.string().nullable().optional(),
  candidate_company: z.string().nullable().optional(),
  candidate_app_ids: z.array(z.string()).optional(),
});
export type EmailScanEvent = z.infer<typeof EmailScanEventSchema>;

export const AmbiguousEmailListResponseSchema = z.object({
  items: z.array(EmailScanEventSchema),
  next_cursor: z.string().nullable(),
});
export type AmbiguousEmailListResponse = z.infer<typeof AmbiguousEmailListResponseSchema>;

export const AmbiguousResolveRequestSchema = z.object({
  action: z.enum(["assign", "dismiss"]),
  tracked_application_id: z.string().nullable().optional(),
});
export type AmbiguousResolveRequest = z.infer<typeof AmbiguousResolveRequestSchema>;

export interface ApplicationsFilter {
  status?: ApplicationStatus | "";
  q?: string;
  limit?: number;
  cursor?: string | null;
}

export interface ExportResult {
  blob: Blob;
  filename: string;
}

async function fetchBinaryWithAuth(url: string, method: "GET" | "POST"): Promise<Response> {
  const correlationId = generateCorrelationId();
  const response = await fetch(url, {
    method,
    headers: {
      [SESSION_HEADER]: getSessionToken(),
      [CORRELATION_HEADER]: correlationId,
    },
  });

  if (!response.ok) {
    let problem = null;
    try {
      const parsed = ProblemDetailsSchema.safeParse(await response.json());
      if (parsed.success) {
        problem = parsed.data;
      }
    } catch {
      /* non-JSON error body */
    }
    const detail = problem?.detail ?? (response.statusText || `Request failed (${response.status})`);
    throw new ApiError(
      detail,
      response.status,
      problem?.error_code ?? `HTTP_${response.status}`,
      detail,
      problem?.correlation_id ?? correlationId,
      problem,
    );
  }

  return response;
}

function parseContentDispositionFilename(
  headerValue: string | null,
  fallback: string,
): string {
  if (!headerValue) {
    return fallback;
  }
  const utf8Match = /filename\*=UTF-8''([^;]+)/i.exec(headerValue);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim().replace(/^"|"$/g, ""));
    } catch {
      /* ignore invalid URI */
    }
  }
  const plainMatch = /filename="?([^";]+)"?/i.exec(headerValue);
  if (plainMatch?.[1]) {
    return plainMatch[1].trim();
  }
  return fallback;
}

export function fetchApplications(
  filters: ApplicationsFilter = {},
): Promise<ApplicationListResponse> {
  const params = new URLSearchParams();
  if (filters.status) {
    params.set("status", filters.status);
  }
  if (filters.q && filters.q.trim()) {
    params.set("q", filters.q.trim());
  }
  if (filters.limit !== undefined) {
    params.set("limit", String(filters.limit));
  }
  if (filters.cursor) {
    params.set("cursor", filters.cursor);
  }
  const query = params.toString();
  return apiRequest(`/api/tracker/v1/applications${query ? `?${query}` : ""}`, {
    method: "GET",
    schema: ApplicationListResponseSchema,
  });
}

export function createApplication(payload: ApplicationCreate): Promise<TrackedApplication> {
  return apiRequest("/api/tracker/v1/applications", {
    method: "POST",
    body: JSON.stringify(ApplicationCreateSchema.parse(payload)),
    idempotencyKey: generateCorrelationId(),
    schema: TrackedApplicationSchema,
  });
}

export function updateApplication(
  id: string,
  payload: ApplicationPatch,
): Promise<TrackedApplication> {
  return apiRequest(`/api/tracker/v1/applications/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(ApplicationPatchSchema.parse(payload)),
    schema: TrackedApplicationSchema,
  });
}

export function deleteApplication(id: string): Promise<DeleteResponse> {
  return apiRequest(`/api/tracker/v1/applications/${encodeURIComponent(id)}`, {
    method: "DELETE",
    schema: DeleteResponseSchema,
  });
}

export async function exportApplications(format: ExportFormat): Promise<ExportResult> {
  const validFormat = ExportFormatSchema.parse(format);
  const response = await fetchBinaryWithAuth(
    `/api/tracker/v1/applications/export?format=${encodeURIComponent(validFormat)}`,
    "GET",
  );
  const blob = await response.blob();
  const filename = parseContentDispositionFilename(
    response.headers.get("Content-Disposition"),
    `jobgers-applications.${validFormat}`,
  );
  return { blob, filename };
}

export function fetchEmailConnection(): Promise<EmailConnection> {
  return apiRequest("/api/email/v1/email/connection", {
    method: "GET",
    schema: EmailConnectionSchema,
  });
}

export function triggerEmailCheck(): Promise<EmailCheckSummary> {
  return apiRequest("/api/email/v1/email/check", {
    method: "POST",
    schema: EmailCheckSummarySchema,
  });
}

export function fetchAmbiguousEmails(
  params: { limit?: number; cursor?: string | null } = {},
): Promise<AmbiguousEmailListResponse> {
  const search = new URLSearchParams();
  if (params.limit !== undefined) {
    search.set("limit", String(params.limit));
  }
  if (params.cursor) {
    search.set("cursor", params.cursor);
  }
  const query = search.toString();
  return apiRequest(`/api/email/v1/email/ambiguous${query ? `?${query}` : ""}`, {
    method: "GET",
    schema: AmbiguousEmailListResponseSchema,
  });
}

export function resolveAmbiguousEmail(
  id: string,
  payload: AmbiguousResolveRequest,
): Promise<EmailScanEvent> {
  return apiRequest(`/api/email/v1/email/ambiguous/${encodeURIComponent(id)}/resolve`, {
    method: "POST",
    body: JSON.stringify(AmbiguousResolveRequestSchema.parse(payload)),
    schema: EmailScanEventSchema,
  });
}

export async function downloadLinkedPackPdf(packId: string): Promise<Blob> {
  const response = await fetchBinaryWithAuth(
    `/api/pack/v1/packs/${encodeURIComponent(packId)}/export/pdf`,
    "POST",
  );
  return response.blob();
}

export function triggerBlobDownload(blob: Blob, filename: string): void {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return;
  }
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}

export const trackerKeys = {
  all: ["tracker"] as const,
  applications: (filters: ApplicationsFilter = {}) =>
    ["tracker", "applications", filters] as const,
  emailConnection: ["tracker", "email-connection"] as const,
  ambiguous: ["tracker", "ambiguous-emails"] as const,
};

export function useApplicationsQuery(filters: ApplicationsFilter = {}) {
  return useQuery({
    queryKey: trackerKeys.applications(filters),
    queryFn: () => fetchApplications(filters),
    retry: false,
  });
}

export function useCreateApplicationMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: ApplicationCreate) => createApplication(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: trackerKeys.all });
    },
  });
}

export function useUpdateApplicationMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: ApplicationPatch }) =>
      updateApplication(id, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: trackerKeys.all });
    },
  });
}

export function useDeleteApplicationMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => deleteApplication(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: trackerKeys.all });
    },
  });
}

export function useEmailConnectionQuery() {
  return useQuery({
    queryKey: trackerKeys.emailConnection,
    queryFn: fetchEmailConnection,
    retry: false,
  });
}

export function useTriggerEmailCheckMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: triggerEmailCheck,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: trackerKeys.all });
      void queryClient.invalidateQueries({ queryKey: trackerKeys.ambiguous });
      void queryClient.invalidateQueries({ queryKey: trackerKeys.emailConnection });
    },
  });
}

export function useAmbiguousEmailsQuery() {
  return useQuery({
    queryKey: trackerKeys.ambiguous,
    queryFn: () => fetchAmbiguousEmails(),
    retry: false,
  });
}

export function useResolveAmbiguousEmailMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: AmbiguousResolveRequest }) =>
      resolveAmbiguousEmail(id, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: trackerKeys.ambiguous });
      void queryClient.invalidateQueries({ queryKey: trackerKeys.all });
    },
  });
}
