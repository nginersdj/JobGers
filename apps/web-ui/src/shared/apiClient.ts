import { z } from "zod";

export const SESSION_HEADER = "X-Jobgers-Session";
export const CORRELATION_HEADER = "X-Correlation-ID";
const SESSION_STORAGE_KEY = "jobgers_session_token";
const DEFAULT_LOCAL_SESSION = (import.meta.env.VITE_JOBGERS_SESSION_TOKEN as string | undefined) || "jobgers-local-session";
const recentCorrelationIds: string[] = [];
let activeSessionToken: string | null = null;

export function getSessionToken(): string {
  if (activeSessionToken !== null) return activeSessionToken;
  try {
    const stored = typeof window !== "undefined" ? window.sessionStorage?.getItem(SESSION_STORAGE_KEY) : null;
    if (stored) return (activeSessionToken = stored);
  } catch { /* ignore */ }
  return (activeSessionToken = DEFAULT_LOCAL_SESSION);
}

export function setSessionToken(token: string): void {
  activeSessionToken = token;
  try {
    if (typeof window !== "undefined") window.sessionStorage?.setItem(SESSION_STORAGE_KEY, token);
  } catch { /* ignore */ }
}

export function generateCorrelationId(): string {
  if (typeof globalThis.crypto?.randomUUID === "function") return globalThis.crypto.randomUUID();
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = Math.floor(Math.random() * 16);
    return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}

export const getRecentCorrelationIds = (): string[] => [...recentCorrelationIds];
export const extractErrorMessage = (err: unknown, fallback: string): string =>
  err instanceof ApiError ? err.detail : err instanceof Error ? err.message : fallback;

export const ProblemDetailsSchema = z.object({
  type: z.string(), title: z.string(), status: z.number().int(), detail: z.string(), error_code: z.string(),
  correlation_id: z.string().nullable().optional(), details: z.record(z.string(), z.unknown()).nullable().optional(),
});
export type ProblemDetails = z.infer<typeof ProblemDetailsSchema>;

export class ApiError extends Error {
  readonly status: number; readonly errorCode: string; readonly detail: string;
  readonly correlationId: string | null; readonly problem: ProblemDetails | null;
  constructor(message: string, status: number, errorCode: string, detail: string, correlationId: string | null = null, problem: ProblemDetails | null = null) {
    super(message);
    this.name = "ApiError"; this.status = status; this.errorCode = errorCode;
    this.detail = detail; this.correlationId = correlationId; this.problem = problem;
  }
}

export interface ApiRequestOptions<T> extends RequestInit {
  schema?: z.ZodType<T>; correlationId?: string; idempotencyKey?: string;
}

export async function apiRequest<T>(url: string, options: ApiRequestOptions<T> = {}): Promise<T> {
  const { schema, correlationId: explicitCid, idempotencyKey, headers, ...init } = options;
  const correlationId = explicitCid ?? generateCorrelationId();
  recentCorrelationIds.push(correlationId);
  if (recentCorrelationIds.length > 25) recentCorrelationIds.shift();

  const merged = new Headers(headers);
  merged.set(SESSION_HEADER, getSessionToken());
  merged.set(CORRELATION_HEADER, correlationId);
  if (idempotencyKey) merged.set("Idempotency-Key", idempotencyKey);
  const isFormData = typeof FormData !== "undefined" && init.body instanceof FormData;
  if (!isFormData && init.body !== undefined && !merged.has("Content-Type")) merged.set("Content-Type", "application/json");

  const response = await fetch(url, { ...init, headers: merged });
  if (!response.ok) {
    let problem: ProblemDetails | null = null;
    try {
      const parsed = ProblemDetailsSchema.safeParse(await response.json());
      if (parsed.success) problem = parsed.data;
    } catch { /* non-JSON */ }
    const detail = problem?.detail ?? (response.statusText || `Request failed (${response.status})`);
    throw new ApiError(detail, response.status, problem?.error_code ?? `HTTP_${response.status}`, detail, problem?.correlation_id ?? correlationId, problem);
  }
  const data: unknown = await response.json();
  return schema ? schema.parse(data) : (data as T);
}

export const PreferredLocationsSchema = z.object({ cities: z.array(z.string()), remote_india: z.boolean() });
export const ExperienceLevelSchema = z.enum(["Entry", "Mid", "Senior", "Lead"]);
export type ExperienceLevel = z.infer<typeof ExperienceLevelSchema>;

export const ProfileUpdateSchema = z.object({
  full_name: z.string().min(1).max(120), email: z.email(), phone: z.string().max(20).nullable().optional(),
  target_titles: z.array(z.string().min(1)).min(1).max(10), preferred_locations: PreferredLocationsSchema,
  experience_level: ExperienceLevelSchema, min_salary_inr: z.number().int().min(0).nullable().optional(),
  exclusions: z.array(z.string()).max(50).default([]),
});
export type ProfileUpdate = z.infer<typeof ProfileUpdateSchema>;

export const ResumeBulletSchema = z.object({
  id: z.string(), profile_id: z.string(), section_type: z.enum(["experience", "project", "education", "skill", "cert"]),
  org_or_title: z.string(), date_range: z.string().nullable().optional(), content_text: z.string(),
  skills_tags: z.array(z.string()), sort_order: z.number().int().min(0),
});
export type ResumeBullet = z.infer<typeof ResumeBulletSchema>;

export const MasterProfileSchema = z.object({
  id: z.string(), full_name: z.string(), email: z.email(), phone: z.string().nullable().optional(),
  target_titles: z.array(z.string()), preferred_locations: PreferredLocationsSchema, experience_level: ExperienceLevelSchema,
  min_salary_inr: z.number().int().nullable().optional(), exclusions: z.array(z.string()),
  source_blob_path: z.string().nullable().optional(), updated_at: z.string(),
});
export type MasterProfile = z.infer<typeof MasterProfileSchema>;

export const ProfileResponseSchema = z.object({ profile: MasterProfileSchema, bullets: z.array(ResumeBulletSchema), bullet_count: z.number().int().min(0) });
export type ProfileResponse = z.infer<typeof ProfileResponseSchema>;
export const ResumeUploadResponseSchema = z.object({ bullets: z.array(ResumeBulletSchema), bullet_count: z.number().int().min(0) });
export type ResumeUploadResponse = z.infer<typeof ResumeUploadResponseSchema>;
export const ClearAllResponseSchema = z.object({ cleared_services: z.array(z.string()), elapsed_ms: z.number().int().min(0) });
export type ClearAllResponse = z.infer<typeof ClearAllResponseSchema>;

export const fetchProfile = () => apiRequest("/api/profile/v1/profile", { method: "GET", schema: ProfileResponseSchema });
export const updateProfile = (payload: ProfileUpdate) =>
  apiRequest("/api/profile/v1/profile", { method: "PUT", body: JSON.stringify(payload), schema: ProfileResponseSchema });
export const uploadResumeFile = (file: File) => {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest("/api/profile/v1/profile/resume/upload", { method: "POST", body: formData, idempotencyKey: generateCorrelationId(), schema: ResumeUploadResponseSchema });
};
export const uploadResumeText = (rawText: string) =>
  apiRequest("/api/profile/v1/profile/resume/upload", { method: "POST", body: JSON.stringify({ raw_text: rawText }), idempotencyKey: generateCorrelationId(), schema: ResumeUploadResponseSchema });
export const clearAllPersonalData = () =>
  apiRequest("/api/profile/v1/data/clear-all", { method: "POST", body: JSON.stringify({ confirm: true }), schema: ClearAllResponseSchema });

export const NotificationSchema = z.object({
  id: z.string(), source_event_id: z.string(), com_type: z.enum(["COM-001", "COM-002", "COM-003", "COM-004", "COM-005"]),
  title: z.string(), body: z.string(), target_route: z.string(), is_read: z.boolean(), is_dismissed: z.boolean(), created_at: z.string(),
});
export type NotificationItem = z.infer<typeof NotificationSchema>;
export const NotificationListResponseSchema = z.object({ unread_count: z.number().int().min(0), items: z.array(NotificationSchema), next_cursor: z.string().nullable() });
export type NotificationListResponse = z.infer<typeof NotificationListResponseSchema>;
export const ReadAllResponseSchema = z.object({ marked_read: z.number().int().min(0) });
export type ReadAllResponse = z.infer<typeof ReadAllResponseSchema>;

export const fetchNotifications = (unreadOnly = false) =>
  apiRequest(`/api/notifications/v1/notifications${unreadOnly ? "?unread_only=true" : ""}`, { method: "GET", schema: NotificationListResponseSchema });
export const dismissNotification = (id: string) =>
  apiRequest(`/api/notifications/v1/notifications/${encodeURIComponent(id)}/dismiss`, { method: "PATCH", schema: NotificationSchema });
export const markAllNotificationsRead = () =>
  apiRequest("/api/notifications/v1/notifications/read-all", { method: "POST", schema: ReadAllResponseSchema });

export const JobSourceTypeSchema = z.enum(["apify_linkedin", "apify_naukri", "greenhouse", "lever", "ashby", "career_page"]);
export type JobSourceType = z.infer<typeof JobSourceTypeSchema>;
export const JobSourceCreateSchema = z.object({ source_type: JobSourceTypeSchema, company_name: z.string().min(1).max(120), source_url: z.url() });
export type JobSourceCreate = z.infer<typeof JobSourceCreateSchema>;
export const JobSourceSchema = z.object({
  id: z.string(), source_type: JobSourceTypeSchema, company_name: z.string(), source_url: z.string(),
  status: z.enum(["Active", "Paused", "NeedsAttention"]), consecutive_failures: z.number().int().min(0),
  last_error: z.string().nullable().optional(), last_checked_at: z.string().nullable().optional(),
});
export type JobSource = z.infer<typeof JobSourceSchema>;
export const createJobSource = (payload: JobSourceCreate) =>
  apiRequest("/api/discovery/v1/sources", { method: "POST", body: JSON.stringify(payload), idempotencyKey: generateCorrelationId(), schema: JobSourceSchema });

export const EmailConnectionPutSchema = z.object({ adapter_type: z.enum(["imap", "gmail_oauth"]), email_address: z.email(), imap_host: z.string().nullable().optional() });
export type EmailConnectionPut = z.infer<typeof EmailConnectionPutSchema>;
export const EmailConnectionSchema = z.object({
  id: z.string(), adapter_type: z.enum(["imap", "gmail_oauth"]), email_address: z.string(),
  imap_host: z.string().nullable().optional(), status: z.enum(["Connected", "Expired", "Disconnected"]), last_checked_at: z.string().nullable().optional(),
});
export type EmailConnection = z.infer<typeof EmailConnectionSchema>;
export const saveEmailConnection = (payload: EmailConnectionPut) =>
  apiRequest("/api/email/v1/email/connection", { method: "PUT", body: JSON.stringify(payload), schema: EmailConnectionSchema });

export interface ServiceHealthItem { id: string; label: string; ready: boolean; status: string; }
const SERVICE_READYZ_TARGETS = [
  { id: "profile", label: "Profile", url: "/api/profile/readyz" },
  { id: "discovery", label: "Discovery", url: "/api/discovery/readyz" },
  { id: "pack", label: "Pack", url: "/api/pack/readyz" },
  { id: "tracker", label: "Tracker", url: "/api/tracker/readyz" },
  { id: "email", label: "Email", url: "/api/email/readyz" },
  { id: "notifications", label: "Notifications", url: "/api/notifications/readyz" },
] as const;

export async function fetchServiceHealth(signal?: AbortSignal): Promise<ServiceHealthItem[]> {
  const results = await Promise.allSettled(
    SERVICE_READYZ_TARGETS.map(async (target) => {
      const response = await fetch(target.url, { method: "GET", signal, headers: { [CORRELATION_HEADER]: generateCorrelationId() } });
      if (!response.ok) return { id: target.id, label: target.label, ready: false, status: `http_${response.status}` };
      const body = (await response.json()) as { status?: string };
      return { id: target.id, label: target.label, ready: body.status === "ready" || body.status === "ok", status: body.status ?? "ready" };
    }),
  );
  return results.map((res, i) =>
    res.status === "fulfilled" ? res.value : { id: SERVICE_READYZ_TARGETS[i].id, label: SERVICE_READYZ_TARGETS[i].label, ready: false, status: "unreachable" },
  );
}
