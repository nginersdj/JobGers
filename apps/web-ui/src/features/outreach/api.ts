import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { apiRequest, generateCorrelationId } from "../../shared/apiClient";

export const PublicContactSchema = z.object({
  name: z.string(),
  title: z.string(),
  profile_url: z.string(),
});
export type PublicContact = z.infer<typeof PublicContactSchema>;

export const OutreachDiscoverRequestSchema = z.object({
  tracked_application_id: z.string().min(1),
  guidance: z.string().max(300).nullable().optional(),
});
export type OutreachDiscoverRequest = z.infer<typeof OutreachDiscoverRequestSchema>;

export const OutreachDraftPatchSchema = z.object({
  draft_message: z.string().min(10).max(2000).optional(),
  mark_sent_manually: z.boolean().optional(),
});
export type OutreachDraftPatch = z.infer<typeof OutreachDraftPatchSchema>;

export const OutreachDraftSchema = z.object({
  id: z.string(),
  tracked_application_id: z.string(),
  contacts: z.array(PublicContactSchema),
  draft_message: z.string(),
  sent_manually_at: z.string().nullable().optional(),
  created_at: z.string(),
});
export type OutreachDraft = z.infer<typeof OutreachDraftSchema>;

export const DeleteResponseSchema = z.object({
  deleted: z.boolean(),
});
export type DeleteResponse = z.infer<typeof DeleteResponseSchema>;

export const TrackedApplicationOptionSchema = z.object({
  id: z.string(),
  company: z.string(),
  role_title: z.string(),
  status: z.string(),
  applied_at: z.string().optional(),
});
export type TrackedApplicationOption = z.infer<typeof TrackedApplicationOptionSchema>;

export const TrackedApplicationsListSchema = z.object({
  items: z.array(TrackedApplicationOptionSchema),
  next_cursor: z.string().nullable(),
});
export type TrackedApplicationsList = z.infer<typeof TrackedApplicationsListSchema>;

export function discoverOutreach(payload: OutreachDiscoverRequest): Promise<OutreachDraft> {
  return apiRequest("/api/outreach/v1/outreach/discover", {
    method: "POST",
    body: JSON.stringify(OutreachDiscoverRequestSchema.parse(payload)),
    idempotencyKey: generateCorrelationId(),
    schema: OutreachDraftSchema,
  });
}

export function fetchOutreachDraft(id: string): Promise<OutreachDraft> {
  return apiRequest(`/api/outreach/v1/outreach/${encodeURIComponent(id)}`, {
    method: "GET",
    schema: OutreachDraftSchema,
  });
}

export function updateOutreachDraft(
  id: string,
  payload: OutreachDraftPatch,
): Promise<OutreachDraft> {
  return apiRequest(`/api/outreach/v1/outreach/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(OutreachDraftPatchSchema.parse(payload)),
    schema: OutreachDraftSchema,
  });
}

export function deleteOutreachDraft(id: string): Promise<DeleteResponse> {
  return apiRequest(`/api/outreach/v1/outreach/${encodeURIComponent(id)}`, {
    method: "DELETE",
    schema: DeleteResponseSchema,
  });
}

export function fetchTrackedApplicationOptions(): Promise<TrackedApplicationsList> {
  return apiRequest("/api/tracker/v1/applications", {
    method: "GET",
    schema: TrackedApplicationsListSchema,
  });
}

export const outreachKeys = {
  all: ["outreach"] as const,
  trackedOptions: ["outreach", "tracked-applications"] as const,
  draft: (id: string) => ["outreach", "draft", id] as const,
};

export function useTrackedApplicationOptionsQuery() {
  return useQuery({
    queryKey: outreachKeys.trackedOptions,
    queryFn: fetchTrackedApplicationOptions,
    retry: false,
  });
}

export function useDiscoverOutreachMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: OutreachDiscoverRequest) => discoverOutreach(payload),
    onSuccess: (created) => {
      queryClient.setQueryData(outreachKeys.draft(created.id), created);
    },
  });
}

export function useUpdateOutreachMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: OutreachDraftPatch }) =>
      updateOutreachDraft(id, payload),
    onSuccess: (updated) => {
      queryClient.setQueryData(outreachKeys.draft(updated.id), updated);
      void queryClient.invalidateQueries({ queryKey: ["tracker"] });
    },
  });
}

export function useDeleteOutreachMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => deleteOutreachDraft(id),
    onSuccess: (_res, id) => {
      queryClient.removeQueries({ queryKey: outreachKeys.draft(id) });
    },
  });
}
