import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, extractErrorMessage } from "../../shared/apiClient";
import { Badge, Toast } from "../../shared/components";
import { navigate, usePathname } from "../../shared/routes";
import { useOfflineStatus } from "../../shared/useOfflineStatus";
import {
  type ApplicationPack,
  useApprovedJobsQuery,
  useCreateApplicationMutation,
  useEditPackMutation,
  useExportPackPdfMutation,
  useGeneratePackMutation,
  usePackQuery,
  useProfileForMappingQuery,
  useRegeneratePackMutation,
  useRevertPackMutation,
} from "./api";
import { ApplyConfirmModal } from "./ApplyConfirmModal";
import { ExportToolbar, type PdfExportError } from "./ExportToolbar";
import { ManualJdModal } from "./ManualJdModal";
import { RegenerateBar } from "./RegenerateBar";

type EditorViewTab = "all" | "resume" | "cover-letter" | "skills";

function parseRouteParams(pathname: string): {
  jobIdFromRoute: string | null;
  packIdFromQuery: string | null;
} {
  let jobIdFromRoute: string | null = null;
  if (pathname.startsWith("/pack/")) {
    const segment = pathname.slice("/pack/".length).split("/")[0]?.trim();
    if (segment) {
      jobIdFromRoute = decodeURIComponent(segment);
    }
  }
  let packIdFromQuery: string | null = null;
  if (typeof window !== "undefined") {
    const params = new URLSearchParams(window.location.search);
    const queryJobId = params.get("jobId")?.trim();
    if (!jobIdFromRoute && queryJobId) {
      jobIdFromRoute = queryJobId;
    }
    const queryPackId = params.get("packId")?.trim();
    if (queryPackId) {
      packIdFromQuery = queryPackId;
    }
  }
  return { jobIdFromRoute, packIdFromQuery };
}

function parseSkillsText(text: string): string[] {
  return text
    .split(/[,\n]/)
    .map((item) => item.trim())
    .filter((item) => item.length > 0);
}

function areStringArraysEqual(a: string[], b: string[]): boolean {
  if (a.length !== b.length) {
    return false;
  }
  return a.every((item, index) => item === b[index]);
}

function formatFileSlug(company?: string, versionNum?: number): string {
  const base = (company ?? "application-pack")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return versionNum ? `${base || "application-pack"}-v${versionNum}` : base || "application-pack";
}

function triggerPdfDownload(filename: string, blob: Blob): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export function PackWorkspacePage() {
  const pathname = usePathname();
  const { jobIdFromRoute, packIdFromQuery } = useMemo(
    () => parseRouteParams(pathname),
    [pathname],
  );
  const { isOffline } = useOfflineStatus();

  const [manualJobId, setManualJobId] = useState<string | null>(null);
  const selectedJobId = manualJobId ?? jobIdFromRoute ?? "";
  const [activePackId, setActivePackId] = useState<string | null>(packIdFromQuery);
  const [activePackSnapshot, setActivePackSnapshot] = useState<ApplicationPack | null>(null);

  const [resumeDraft, setResumeDraft] = useState("");
  const [coverLetterDraft, setCoverLetterDraft] = useState("");
  const [skillsDraftText, setSkillsDraftText] = useState("");
  const [editorTab, setEditorTab] = useState<EditorViewTab>("all");

  const [generateError, setGenerateError] = useState<string | null>(null);
  const [editError, setEditError] = useState<string | null>(null);
  const [regenerateError, setRegenerateError] = useState<string | null>(null);
  const [pdfError, setPdfError] = useState<PdfExportError | null>(null);
  const [applyError, setApplyError] = useState<string | null>(null);

  const [manualJdOpen, setManualJdOpen] = useState(false);
  const [manualJdError, setManualJdError] = useState<string | null>(null);
  const [applyModalOpen, setApplyModalOpen] = useState(false);
  const [toastState, setToastState] = useState<{
    open: boolean;
    title: string;
    description?: string;
    variant: "default" | "success" | "error";
  }>({ open: false, title: "", variant: "default" });

  const approvedJobsQuery = useApprovedJobsQuery();
  const packQuery = usePackQuery(activePackId);
  const profileQuery = useProfileForMappingQuery();

  const generateMutation = useGeneratePackMutation();
  const regenerateMutation = useRegeneratePackMutation();
  const editMutation = useEditPackMutation();
  const revertMutation = useRevertPackMutation();
  const exportPdfMutation = useExportPackPdfMutation();
  const createAppMutation = useCreateApplicationMutation();

  const activePack = packQuery.data ?? activePackSnapshot;
  const parsedSkillsDraft = useMemo(() => parseSkillsText(skillsDraftText), [skillsDraftText]);

  const isDirty = useMemo(() => {
    if (!activePack) {
      return false;
    }
    return (
      resumeDraft !== activePack.resume_tex_source ||
      coverLetterDraft !== activePack.cover_letter_text ||
      !areStringArraysEqual(parsedSkillsDraft, activePack.recommended_skills)
    );
  }, [activePack, resumeDraft, coverLetterDraft, parsedSkillsDraft]);

  const lastSyncedPackKeyRef = useRef<string | null>(null);

  const syncDraftsFromPack = (pack: ApplicationPack) => {
    setActivePackSnapshot(pack);
    setActivePackId(pack.id);
    setResumeDraft(pack.resume_tex_source);
    setCoverLetterDraft(pack.cover_letter_text);
    setSkillsDraftText(pack.recommended_skills.join(", "));
    lastSyncedPackKeyRef.current = `${pack.id}:${pack.version_num}:${pack.status}`;
  };

  useEffect(() => {
    if (packQuery.data && !isDirty) {
      const key = `${packQuery.data.id}:${packQuery.data.version_num}:${packQuery.data.status}`;
      if (lastSyncedPackKeyRef.current !== key) {
        syncDraftsFromPack(packQuery.data);
      }
    }
  }, [packQuery.data, isDirty]);

  useEffect(() => {
    if (!isDirty || typeof window === "undefined") {
      return;
    }
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => {
      window.removeEventListener("beforeunload", handleBeforeUnload);
    };
  }, [isDirty]);

  const approvedJobs = approvedJobsQuery.data?.items ?? [];
  const effectiveJobId = selectedJobId || activePack?.job_listing_id || "";
  const selectedJob = approvedJobs.find((job) => job.id === effectiveJobId) ?? null;

  const bulletMap = useMemo(() => {
    const map = new Map<string, { orgOrTitle: string; sectionType: string; contentText: string }>();
    for (const bullet of profileQuery.data?.bullets ?? []) {
      map.set(bullet.id, {
        orgOrTitle: bullet.org_or_title,
        sectionType: bullet.section_type,
        contentText: bullet.content_text,
      });
    }
    return map;
  }, [profileQuery.data?.bullets]);

  const handleGenerate = async (manualJdText?: string) => {
    if (!effectiveJobId || isOffline) {
      return;
    }
    setGenerateError(null);
    setManualJdError(null);
    try {
      const pack = await generateMutation.mutateAsync({
        job_listing_id: effectiveJobId,
        manual_jd_text: manualJdText ?? null,
      });
      syncDraftsFromPack(pack);
      setManualJdOpen(false);
      setPdfError(null);
      setToastState({
        open: true,
        title: `Application Pack v${pack.version_num} generated`,
        description: `Provider: ${pack.llm_provider_used}`,
        variant: "success",
      });
    } catch (err) {
      if (err instanceof ApiError && err.errorCode === "JD_UNREADABLE") {
        if (manualJdText) {
          setManualJdError(err.detail);
        } else {
          setManualJdOpen(true);
        }
        return;
      }
      const message = extractErrorMessage(
        err,
        "Failed to generate application pack. Your current workspace state is preserved.",
      );
      if (manualJdText) {
        setManualJdError(message);
      } else {
        setGenerateError(message);
      }
    }
  };

  const handleSaveEdits = async () => {
    if (!activePack) {
      return;
    }
    setEditError(null);
    try {
      const updated = await editMutation.mutateAsync({
        packId: activePack.id,
        payload: {
          resume_tex_source: resumeDraft,
          cover_letter_text: coverLetterDraft,
          recommended_skills: parsedSkillsDraft,
        },
      });
      syncDraftsFromPack(updated);
      setToastState({
        open: true,
        title: "Edits saved",
        description: `Pack v${updated.version_num} updated cleanly.`,
        variant: "success",
      });
    } catch (err) {
      setEditError(
        extractErrorMessage(err, "Failed to save edits. Your unsaved changes are preserved."),
      );
    }
  };

  const handleRegenerate = async (guidance: string) => {
    if (!activePack || isOffline) {
      return;
    }
    setRegenerateError(null);
    try {
      const updated = await regenerateMutation.mutateAsync({
        packId: activePack.id,
        guidance,
      });
      syncDraftsFromPack(updated);
      setPdfError(null);
      setToastState({
        open: true,
        title: `Regenerated as v${updated.version_num}`,
        variant: "success",
      });
    } catch (err) {
      setRegenerateError(
        extractErrorMessage(
          err,
          "Regeneration failed. Your unsaved edits have been preserved.",
        ),
      );
    }
  };

  const handleRevert = async () => {
    if (!activePack || activePack.version_num <= 1) {
      return;
    }
    setRegenerateError(null);
    try {
      const reverted = await revertMutation.mutateAsync(activePack.id);
      syncDraftsFromPack(reverted);
      setPdfError(null);
      setToastState({
        open: true,
        title: `Reverted to v${reverted.version_num}`,
        variant: "success",
      });
    } catch (err) {
      setRegenerateError(
        extractErrorMessage(err, "Could not revert pack version. Your edits are preserved."),
      );
    }
  };

  const handleDownloadPdf = async () => {
    if (!activePack) {
      return;
    }
    setPdfError(null);
    try {
      const blob = await exportPdfMutation.mutateAsync(activePack.id);
      const slug = formatFileSlug(selectedJob?.company, activePack.version_num);
      triggerPdfDownload(`${slug}-resume.pdf`, blob);
    } catch (err) {
      const message = extractErrorMessage(err, "PDF rendering failed.");
      const texSource =
        err instanceof ApiError &&
        err.problem?.details &&
        typeof err.problem.details.tex_source === "string"
          ? err.problem.details.tex_source
          : resumeDraft;
      setPdfError({ message, texSource });
    }
  };

  const handleMarkApplied = async ({
    appliedAt,
    notes,
  }: {
    appliedAt: string | null;
    notes: string | null;
  }) => {
    if (!activePack) {
      return;
    }
    setApplyError(null);
    try {
      const created = await createAppMutation.mutateAsync({
        job_listing_id: effectiveJobId || activePack.job_listing_id,
        application_pack_id: activePack.id,
        company: selectedJob?.company ?? "Target Company",
        role_title: selectedJob?.title ?? "Target Role",
        job_url: selectedJob?.job_url ?? null,
        applied_at: appliedAt,
        notes,
      });
      setApplyModalOpen(false);
      setToastState({
        open: true,
        title: "Application logged in Tracker",
        description: `${created.role_title} at ${created.company} marked as Applied.`,
        variant: "success",
      });
    } catch (err) {
      setApplyError(extractErrorMessage(err, "Failed to log application in tracker."));
    }
  };

  const fileSlug = formatFileSlug(selectedJob?.company, activePack?.version_num);

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 border-b border-slate-200 pb-4 md:flex-row md:items-center md:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Application Pack Workspace
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Generate, inspect, edit, export, and confirm your tailored resume and cover letter.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {activePack ? (
            <Badge variant="info">
              v{activePack.version_num} · {activePack.status}
            </Badge>
          ) : null}
          {isDirty ? <Badge variant="warning">Unsaved Edits</Badge> : null}
          <button
            type="button"
            onClick={() => {
              setApplyError(null);
              setApplyModalOpen(true);
            }}
            disabled={!activePack}
            className="rounded-md bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            Apply &amp; Mark Applied
          </button>
        </div>
      </header>

      <section
        aria-label="Target job selection and pack generation"
        className="rounded-lg border border-slate-200 bg-white p-4 shadow-xs"
      >
        <div className="flex flex-col gap-3 md:flex-row md:items-end">
          <div className="flex-1">
            <label
              htmlFor="approved-job-select"
              className="block text-sm font-medium text-slate-900"
            >
              Approved Job Listing
            </label>
            <select
              id="approved-job-select"
              value={selectedJobId}
              onChange={(event) => {
                setManualJobId(event.target.value);
                setGenerateError(null);
              }}
              className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-xs focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            >
              <option value="">Select an Approved job...</option>
              {approvedJobs.map((job) => (
                <option key={job.id} value={job.id}>
                  {job.title} — {job.company} ({job.location_india})
                </option>
              ))}
              {selectedJobId && !approvedJobs.some((j) => j.id === selectedJobId) ? (
                <option value={selectedJobId}>Job ID: {selectedJobId}</option>
              ) : null}
            </select>
          </div>

          <button
            type="button"
            onClick={() => void handleGenerate()}
            disabled={isOffline || !effectiveJobId || generateMutation.isPending}
            className="rounded-md bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {generateMutation.isPending ? "Generating Pack..." : "Generate Application Pack"}
          </button>
        </div>

        {generateError ? (
          <div
            role="alert"
            className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900"
          >
            <span>{generateError}</span>
            <button
              type="button"
              onClick={() => void handleGenerate()}
              disabled={isOffline || generateMutation.isPending}
              className="rounded border border-red-400 bg-white px-3 py-1 text-xs font-semibold text-red-900 hover:bg-red-100 disabled:opacity-50"
            >
              Retry
            </button>
          </div>
        ) : null}
      </section>

      <RegenerateBar
        versionNum={activePack?.version_num ?? 1}
        hasPack={Boolean(activePack)}
        isOffline={isOffline}
        isRegenerating={regenerateMutation.isPending}
        isReverting={revertMutation.isPending}
        errorMessage={regenerateError}
        onRegenerate={(guidance) => void handleRegenerate(guidance)}
        onRevert={() => void handleRevert()}
      />

      <ExportToolbar
        hasPack={Boolean(activePack)}
        isExportingPdf={exportPdfMutation.isPending}
        pdfError={pdfError}
        resumeTexSource={resumeDraft}
        coverLetterText={coverLetterDraft}
        recommendedSkills={parsedSkillsDraft}
        fileSlug={fileSlug}
        onDownloadPdf={() => void handleDownloadPdf()}
        onDismissPdfError={() => setPdfError(null)}
      />

      {!activePack ? (
        <section className="rounded-lg border border-dashed border-slate-300 bg-white p-8 text-center">
          <h2 className="text-base font-semibold text-slate-900">
            No Application Pack Loaded Yet
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Select an Approved job above and click{" "}
            <span className="font-medium text-slate-900">Generate Application Pack</span> to
            create your tailored LaTeX resume, cover letter, and skills list.
          </p>
        </section>
      ) : (
        <div className="space-y-6">
          <section
            aria-label="Master bullet truthfulness mapping"
            className="rounded-lg border border-slate-200 bg-white p-4 shadow-xs"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Master-Bullet Truthfulness Mapping (BR-001)
                </h2>
                <p className="text-xs text-slate-600">
                  Every resume claim is grounded in the selected verified master profile bullets.
                </p>
              </div>
              <Badge variant="success">
                {activePack.selected_bullet_ids.length} Verified Bullets Used
              </Badge>
            </div>

            {activePack.selected_bullet_ids.length === 0 ? (
              <p className="mt-3 text-xs text-slate-600">No bullet IDs recorded on this pack.</p>
            ) : (
              <ul className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-2">
                {activePack.selected_bullet_ids.map((bulletId) => {
                  const resolved = bulletMap.get(bulletId);
                  return (
                    <li
                      key={bulletId}
                      className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs"
                    >
                      {resolved ? (
                        <>
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-slate-900">
                              {resolved.orgOrTitle}
                            </span>
                            <Badge variant="default">{resolved.sectionType}</Badge>
                          </div>
                          <p className="mt-1 text-slate-700">{resolved.contentText}</p>
                        </>
                      ) : (
                        <div className="font-mono text-slate-700">Bullet ID: {bulletId}</div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section
            aria-label="Application pack editors"
            className="space-y-4 rounded-lg border border-slate-200 bg-white p-4 shadow-xs"
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
              <div role="tablist" aria-label="Editor sections" className="flex flex-wrap gap-2">
                {(
                  [
                    { id: "all", label: "Side-by-Side" },
                    { id: "resume", label: "Resume (LaTeX)" },
                    { id: "cover-letter", label: "Cover Letter" },
                    { id: "skills", label: "Recommended Skills" },
                  ] as const
                ).map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={editorTab === tab.id}
                    onClick={() => setEditorTab(tab.id)}
                    className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                      editorTab === tab.id
                        ? "bg-slate-900 text-white"
                        : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              <button
                type="button"
                onClick={() => void handleSaveEdits()}
                disabled={!isDirty || editMutation.isPending}
                className="rounded-md bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {editMutation.isPending ? "Saving..." : "Save Edits"}
              </button>
            </div>

            {editError ? (
              <div
                role="alert"
                className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900"
              >
                {editError}
              </div>
            ) : null}

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              {editorTab === "all" || editorTab === "resume" ? (
                <div className={editorTab === "resume" ? "lg:col-span-2" : ""}>
                  <label
                    htmlFor="resume-tex-editor"
                    className="block text-sm font-semibold text-slate-900"
                  >
                    Resume (LaTeX Source)
                  </label>
                  <textarea
                    id="resume-tex-editor"
                    rows={16}
                    value={resumeDraft}
                    onChange={(event) => setResumeDraft(event.target.value)}
                    className="mt-1.5 w-full rounded-md border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-xs text-slate-900 shadow-xs focus:border-blue-600 focus:bg-white focus:outline-none focus:ring-2 focus:ring-blue-600/20"
                  />
                </div>
              ) : null}

              {editorTab === "all" || editorTab === "cover-letter" ? (
                <div className={editorTab === "cover-letter" ? "lg:col-span-2" : ""}>
                  <label
                    htmlFor="cover-letter-editor"
                    className="block text-sm font-semibold text-slate-900"
                  >
                    Cover Letter
                  </label>
                  <textarea
                    id="cover-letter-editor"
                    rows={16}
                    value={coverLetterDraft}
                    onChange={(event) => setCoverLetterDraft(event.target.value)}
                    className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-xs focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
                  />
                </div>
              ) : null}
            </div>

            {editorTab === "all" || editorTab === "skills" ? (
              <div>
                <label
                  htmlFor="recommended-skills-editor"
                  className="block text-sm font-semibold text-slate-900"
                >
                  Recommended Skills (comma-separated)
                </label>
                <input
                  id="recommended-skills-editor"
                  type="text"
                  value={skillsDraftText}
                  onChange={(event) => setSkillsDraftText(event.target.value)}
                  className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-xs focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
                />
                {parsedSkillsDraft.length > 0 ? (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {parsedSkillsDraft.map((skill, index) => (
                      <Badge key={`${skill}-${index}`} variant="info">
                        {skill}
                      </Badge>
                    ))}
                  </div>
                ) : null}
              </div>
            ) : null}
          </section>
        </div>
      )}

      <ManualJdModal
        open={manualJdOpen}
        onOpenChange={(open) => {
          setManualJdOpen(open);
          if (!open) {
            setManualJdError(null);
          }
        }}
        jobTitle={selectedJob?.title}
        companyName={selectedJob?.company}
        isSubmitting={generateMutation.isPending}
        errorMessage={manualJdError}
        onSubmit={(text) => void handleGenerate(text)}
      />

      <ApplyConfirmModal
        open={applyModalOpen}
        onOpenChange={setApplyModalOpen}
        job={
          selectedJob
            ? {
                id: selectedJob.id,
                title: selectedJob.title,
                company: selectedJob.company,
                job_url: selectedJob.job_url,
              }
            : activePack
              ? {
                  id: activePack.job_listing_id,
                  title: "Target Role",
                  company: "Target Company",
                  job_url: "",
                }
              : null
        }
        packId={activePack?.id ?? null}
        isSubmitting={createAppMutation.isPending}
        errorMessage={applyError}
        onMarkApplied={(payload) => void handleMarkApplied(payload)}
        onWithdrawSkip={() => {
          setApplyError(null);
          setApplyModalOpen(false);
        }}
      />

      <Toast
        open={toastState.open}
        onOpenChange={(open) => setToastState((prev) => ({ ...prev, open }))}
        title={toastState.title}
        description={toastState.description}
        variant={toastState.variant}
      />

      {toastState.open && toastState.title === "Application logged in Tracker" ? (
        <div className="flex justify-end">
          <button
            type="button"
            onClick={() => navigate("/tracker")}
            className="text-sm font-semibold text-blue-700 underline hover:text-blue-900"
          >
            View in Application Tracker
          </button>
        </div>
      ) : null}
    </div>
  );
}

export default PackWorkspacePage;
