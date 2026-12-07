import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import {
  apiRequest,
  extractErrorMessage,
  generateCorrelationId,
  JobSourceCreateSchema,
  JobSourceSchema,
  JobSourceTypeSchema,
  type JobSource,
  type JobSourceCreate,
  type JobSourceType,
} from "../../shared/apiClient";

export {
  extractErrorMessage,
  JobSourceCreateSchema,
  JobSourceSchema,
  JobSourceTypeSchema,
  type JobSource,
  type JobSourceCreate,
  type JobSourceType,
};

const ACTIVE_RUN_STORAGE_KEY = "jobgers_active_discovery_run_id";

export const JobSourceStatusSchema = z.enum(["Active", "Paused", "NeedsAttention"]);
export type JobSourceStatus = z.infer<typeof JobSourceStatusSchema>;

export const JobSourceListResponseSchema = z.object({
  items: z.array(JobSourceSchema),
  next_cursor: z.string().nullable(),
});
export type JobSourceListResponse = z.infer<typeof JobSourceListResponseSchema>;

export const JobSourcePatchSchema = z.object({
  company_name: z.string().min(1).max(120).optional(),
  source_url: z.url().optional(),
  status: JobSourceStatusSchema.optional(),
});
export type JobSourcePatch = z.infer<typeof JobSourcePatchSchema>;

export const DeleteResponseSchema = z.object({
  deleted: z.boolean(),
});
export type DeleteResponse = z.infer<typeof DeleteResponseSchema>;

export const FetchAcceptedResponseSchema = z.object({
  run_id: z.string(),
});
export type FetchAcceptedResponse = z.infer<typeof FetchAcceptedResponseSchema>;

export const DiscoverySourceProgressSchema = z.object({
  source_id: z.string(),
  company_name: z.string(),
  state: z.enum(["pending", "running", "completed", "failed"]),
  found_count: z.number().int().min(0),
  error: z.string().nullable().optional(),
});
export type DiscoverySourceProgress = z.infer<typeof DiscoverySourceProgressSchema>;

export const DiscoveryRunStatusSchema = z.object({
  run_id: z.string(),
  status: z.enum(["running", "completed", "failed"]),
  new_unique_count: z.number().int().min(0),
  sources: z.array(DiscoverySourceProgressSchema),
  partial_errors: z.array(z.string()),
});
export type DiscoveryRunStatus = z.infer<typeof DiscoveryRunStatusSchema>;

export const JobListingStatusSchema = z.enum(["New", "Approved", "Skipped", "Archived", "Applied", "Expired"]);
export type JobListingStatus = z.infer<typeof JobListingStatusSchema>;

export const JobListingSchema = z.object({
  id: z.string(),
  source_id: z.string().nullable().optional(),
  title: z.string().min(1).max(200),
  company: z.string().min(1).max(150),
  location_india: z.string(),
  salary_inr_min: z.number().int().min(0).nullable().optional(),
  salary_inr_max: z.number().int().min(0).nullable().optional(),
  job_url: z.string(),
  description_text: z.string().max(50000).nullable().optional(),
  status: JobListingStatusSchema,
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

export const JobStatusPatchSchema = z.object({
  status: JobListingStatusSchema,
  description_text: z.string().max(50000).nullable().optional(),
});
export type JobStatusPatch = z.infer<typeof JobStatusPatchSchema>;

export interface ListJobsParams {
  status?: JobListingStatus | null;
  company?: string | null;
  source?: string | null;
  q?: string | null;
  limit?: number;
  cursor?: string | null;
}

export function getActiveDiscoveryRunId(): string | null {
  try {
    return typeof window !== "undefined" ? window.sessionStorage?.getItem(ACTIVE_RUN_STORAGE_KEY) ?? null : null;
  } catch {
    return null;
  }
}

export function setActiveDiscoveryRunId(runId: string | null): void {
  try {
    if (typeof window === "undefined" || !window.sessionStorage) return;
    if (runId) {
      window.sessionStorage.setItem(ACTIVE_RUN_STORAGE_KEY, runId);
    } else {
      window.sessionStorage.removeItem(ACTIVE_RUN_STORAGE_KEY);
    }
  } catch {
    /* ignore storage errors in restricted contexts */
  }
}

export const feedQueryKeys = {
  sources: ["discovery", "sources"] as const,
  jobs: (params: ListJobsParams = {}) => ["discovery", "jobs", params] as const,
  run: (runId: string) => ["discovery", "run", runId] as const,
};

export function listSources(limit?: number, cursor?: string | null): Promise<JobSourceListResponse> {
  const qs = new URLSearchParams();
  if (limit !== undefined) qs.set("limit", String(limit));
  if (cursor) qs.set("cursor", cursor);
  const query = qs.toString();
  return apiRequest(`/api/discovery/v1/sources${query ? `?${query}` : ""}`, {
    method: "GET",
    schema: JobSourceListResponseSchema,
  });
}

export function createSource(payload: JobSourceCreate): Promise<JobSource> {
  return apiRequest("/api/discovery/v1/sources", {
    method: "POST",
    body: JSON.stringify(payload),
    idempotencyKey: generateCorrelationId(),
    schema: JobSourceSchema,
  });
}

export function updateSource(id: string, patch: JobSourcePatch): Promise<JobSource> {
  return apiRequest(`/api/discovery/v1/sources/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
    schema: JobSourceSchema,
  });
}

export function deleteSource(id: string): Promise<DeleteResponse> {
  return apiRequest(`/api/discovery/v1/sources/${encodeURIComponent(id)}`, {
    method: "DELETE",
    schema: DeleteResponseSchema,
  });
}

export function triggerDiscoveryFetch(): Promise<FetchAcceptedResponse> {
  return apiRequest("/api/discovery/v1/discovery/fetch", {
    method: "POST",
    body: JSON.stringify({}),
    schema: FetchAcceptedResponseSchema,
  });
}

export function getDiscoveryRun(runId: string): Promise<DiscoveryRunStatus> {
  return apiRequest(`/api/discovery/v1/discovery/runs/${encodeURIComponent(runId)}`, {
    method: "GET",
    schema: DiscoveryRunStatusSchema,
  });
}

export function listJobs(params: ListJobsParams = {}): Promise<JobListResponse> {
  const qs = new URLSearchParams();
  if (params.status) qs.set("status", params.status);
  if (params.company) qs.set("company", params.company);
  if (params.source) qs.set("source", params.source);
  if (params.q) qs.set("q", params.q);
  if (params.limit !== undefined) qs.set("limit", String(params.limit));
  if (params.cursor) qs.set("cursor", params.cursor);
  const query = qs.toString();
  return apiRequest(`/api/discovery/v1/jobs${query ? `?${query}` : ""}`, {
    method: "GET",
    schema: JobListResponseSchema,
  });
}

export function updateJobStatus(id: string, patch: JobStatusPatch): Promise<JobListing> {
  return apiRequest(`/api/discovery/v1/jobs/${encodeURIComponent(id)}/status`, {
    method: "PATCH",
    body: JSON.stringify(patch),
    schema: JobListingSchema,
  });
}

export function useSourcesQuery() {
  return useQuery({
    queryKey: feedQueryKeys.sources,
    queryFn: () => listSources(),
  });
}

export function useCreateSourceMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: createSource,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: feedQueryKeys.sources });
    },
  });
}

export function useUpdateSourceMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: JobSourcePatch }) => updateSource(id, patch),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: feedQueryKeys.sources });
    },
  });
}

export function useDeleteSourceMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: deleteSource,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: feedQueryKeys.sources });
    },
  });
}

export function useJobsQuery(params: ListJobsParams = {}, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: feedQueryKeys.jobs(params),
    queryFn: () => listJobs(params),
    enabled: options.enabled ?? true,
  });
}

export function useTriggerFetchMutation() {
  return useMutation({
    mutationFn: triggerDiscoveryFetch,
    onSuccess: (data) => {
      setActiveDiscoveryRunId(data.run_id);
    },
  });
}

export function useDiscoveryRunQuery(runId: string | null) {
  return useQuery({
    queryKey: feedQueryKeys.run(runId ?? ""),
    queryFn: () => getDiscoveryRun(runId as string),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "completed" || status === "failed" ? false : 1500;
    },
    retry: false,
  });
}

export function useUpdateJobStatusMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: JobStatusPatch }) => updateJobStatus(id, patch),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["discovery", "jobs"] });
    },
  });
}
