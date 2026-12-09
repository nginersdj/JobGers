import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { apiRequest } from "../../shared/apiClient";

export const SilentApplicationSummarySchema = z.object({
  id: z.string(),
  company: z.string(),
  role_title: z.string(),
  applied_at: z.string(),
  last_status_change_at: z.string(),
  days_since_update: z.number().int().min(0),
});
export type SilentApplicationSummary = z.infer<typeof SilentApplicationSummarySchema>;

export const InsightsResponseSchema = z.object({
  total_applications: z.number().int().min(0),
  min_threshold_met: z.boolean(),
  by_status: z.record(z.string(), z.number().int().min(0)),
  response_rate_pct: z.number().min(0).max(100),
  silent_applications: z.array(SilentApplicationSummarySchema).default([]),
});
export type InsightsResponse = z.infer<typeof InsightsResponseSchema>;

export function fetchInsights(): Promise<InsightsResponse> {
  return apiRequest("/api/tracker/v1/insights", {
    method: "GET",
    schema: InsightsResponseSchema,
  });
}

export const insightsKeys = {
  all: ["insights"] as const,
  summary: ["insights", "summary"] as const,
};

export function useInsightsQuery() {
  return useQuery({
    queryKey: insightsKeys.summary,
    queryFn: fetchInsights,
    retry: false,
  });
}
