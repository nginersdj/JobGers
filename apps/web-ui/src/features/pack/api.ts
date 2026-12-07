import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import {
  ApiError,
  CORRELATION_HEADER,
  ProblemDetailsSchema,
  SESSION_HEADER,
  apiRequest,
  fetchProfile,
  generateCorrelationId,
  getSessionToken,
} from "../../shared/apiClient";

export const PackStatusSchema = z.enum(["Drafting", "Ready", "Edited", "Exported", "Failed"]);
export type PackStatus = z.infer<typeof PackStatusSchema>;

export const ApplicationPackSchema = z.object({
  id: z.string(),
  job_listing_id: z.string(),
  version_num: z.number().int().min(1),
  status: PackStatusSchema,
  selected_bullet_ids: z.array(z.string()),
  resume_tex_source: z.string(),
  cover_letter_text: z.string(),
  recommended_skills: z.array(z.string()),
  guidance_prompt: z.string().nullable().optional(),
  pdf_blob_path: z.string().nullable().optional(),
  llm_provider_used: z.string(),
  token_cost_usd: z.number().min(0),
  created_at: z.string(),
});
export type ApplicationPack = z.infer<typeof ApplicationPackSchema>;

export const PackGenerateRequestSchema = z.object({
  job_listing_id: z.string(),
  manual_jd_text: z.string().max(50000).nullable().optional(),
});
export type PackGenerateRequest = z.infer<typeof PackGenerateRequestSchema>;

export const PackRegenerateRequestSchema = z.object({
  guidance: z.string().min(1).max(300),
});
export type PackRegenerateRequest = z.infer<typeof PackRegenerateRequestSchema>;

export const PackEditRequestSchema = z.object({
  resume_tex_source: z.string(),
  cover_letter_text: z.string(),
  recommended_skills: z.array(z.string()),
});
export type PackEditRequest = z.infer<typeof PackEditRequestSchema>;

export const ApplicationStatusSchema = z.enum([
  "Applied",
  "UnderReview",
  "Interview",
  "Offer",
  "Rejected",
  "Withdrawn",
]);
export type ApplicationStatus = z.infer<typeof ApplicationStatusSchema>;

export const TimelineEntrySchema = z.object({
  timestamp: z.string(),
  event: z.string(),
  detail: z.string(),
});
export type TimelineEntry = z.infer<typeof TimelineEntrySchema>;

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

export const JobStatusSchema = z.enum([
  "New",
  "Approved",
  "Skipped",
  "Archived",
  "Applied",
  "Expired",
]);
export type JobStatus = z.infer<typeof JobStatusSchema>;

export const JobListingSchema = z.object({
  id: z.string(),
  source_id: z.string().nullable().optional(),
  title: z.string(),
  company: z.string(),
  location_india: z.string(),
  salary_inr_min: z.number().int().nullable().optional(),
  salary_inr_max: z.number().int().nullable().optional(),
  job_url: z.string(),
  description_text: z.string().nullable().optional(),
  status: JobStatusSchema,
  first_seen_at: z.string(),
  archived_at: z.string().nullable().optional(),
  age_days: z.number().int().min(0).optional(),
});
export type JobListing = z.infer<typeof JobListingSchema>;

export const JobListResponseSchema = z.object({
  items: z.array(JobListingSchema),
  next_cursor: z.string().nullable(),
});
export type JobListResponse = z.infer<typeof JobListResponseSchema>;

export const generatePack = (payload: PackGenerateRequest): Promise<ApplicationPack> =>
  apiRequest("/api/pack/v1/packs/generate", {
    method: "POST",
    body: JSON.stringify(PackGenerateRequestSchema.parse(payload)),
    idempotencyKey: generateCorrelationId(),
    schema: ApplicationPackSchema,
  });

export const regeneratePack = (
  packId: string,
  payload: PackRegenerateRequest,
): Promise<ApplicationPack> =>
  apiRequest(`/api/pack/v1/packs/${encodeURIComponent(packId)}/regenerate`, {
    method: "POST",
    body: JSON.stringify(PackRegenerateRequestSchema.parse(payload)),
    idempotencyKey: generateCorrelationId(),
    schema: ApplicationPackSchema,
  });

export const fetchPack = (packId: string): Promise<ApplicationPack> =>
  apiRequest(`/api/pack/v1/packs/${encodeURIComponent(packId)}`, {
    method: "GET",
    schema: ApplicationPackSchema,
  });

export const editPack = (packId: string, payload: PackEditRequest): Promise<ApplicationPack> =>
  apiRequest(`/api/pack/v1/packs/${encodeURIComponent(packId)}`, {
    method: "PATCH",
    body: JSON.stringify(PackEditRequestSchema.parse(payload)),
    schema: ApplicationPackSchema,
  });

export const revertPack = (packId: string): Promise<ApplicationPack> =>
  apiRequest(`/api/pack/v1/packs/${encodeURIComponent(packId)}/revert`, {
    method: "POST",
    schema: ApplicationPackSchema,
  });

export async function exportPackPdf(packId: string): Promise<Blob> {
  const correlationId = generateCorrelationId();
  const response = await fetch(`/api/pack/v1/packs/${encodeURIComponent(packId)}/export/pdf`, {
    method: "POST",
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

  return response.blob();
}

export const createTrackedApplication = (
  payload: ApplicationCreate,
): Promise<TrackedApplication> =>
  apiRequest("/api/tracker/v1/applications", {
    method: "POST",
    body: JSON.stringify(ApplicationCreateSchema.parse(payload)),
    idempotencyKey: generateCorrelationId(),
    schema: TrackedApplicationSchema,
  });

export const fetchApprovedJobs = (): Promise<JobListResponse> =>
  apiRequest("/api/discovery/v1/jobs?status=Approved&limit=50", {
    method: "GET",
    schema: JobListResponseSchema,
  });

export const packKeys = {
  all: ["pack"] as const,
  detail: (id: string) => ["pack", "detail", id] as const,
  approvedJobs: ["pack", "approved-jobs"] as const,
  profile: ["pack", "profile"] as const,
};

export function useApprovedJobsQuery(enabled = true) {
  return useQuery({
    queryKey: packKeys.approvedJobs,
    queryFn: fetchApprovedJobs,
    enabled,
    retry: false,
  });
}

export function usePackQuery(packId: string | null) {
  return useQuery({
    queryKey: packKeys.detail(packId ?? "none"),
    queryFn: () => fetchPack(packId as string),
    enabled: Boolean(packId),
    retry: false,
  });
}

export function useProfileForMappingQuery() {
  return useQuery({
    queryKey: packKeys.profile,
    queryFn: fetchProfile,
    retry: false,
  });
}

export function useGeneratePackMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: generatePack,
    onSuccess: (pack) => {
      queryClient.setQueryData(packKeys.detail(pack.id), pack);
    },
  });
}

export function useRegeneratePackMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ packId, guidance }: { packId: string; guidance: string }) =>
      regeneratePack(packId, { guidance }),
    onSuccess: (pack) => {
      queryClient.setQueryData(packKeys.detail(pack.id), pack);
    },
  });
}

export function useEditPackMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ packId, payload }: { packId: string; payload: PackEditRequest }) =>
      editPack(packId, payload),
    onSuccess: (pack) => {
      queryClient.setQueryData(packKeys.detail(pack.id), pack);
    },
  });
}

export function useRevertPackMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (packId: string) => revertPack(packId),
    onSuccess: (pack) => {
      queryClient.setQueryData(packKeys.detail(pack.id), pack);
    },
  });
}

export function useExportPackPdfMutation() {
  return useMutation({
    mutationFn: (packId: string) => exportPackPdf(packId),
  });
}

export function useCreateApplicationMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: createTrackedApplication,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: packKeys.approvedJobs });
    },
  });
}
