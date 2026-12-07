import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef, useState, type ChangeEvent, type FormEvent, type ReactNode } from "react";
import {
  createJobSource, extractErrorMessage, fetchProfile, saveEmailConnection, updateProfile, uploadResumeFile, uploadResumeText,
  type EmailConnection, type ExperienceLevel, type JobSource, type JobSourceType, type MasterProfile, type ProfileResponse, type ResumeBullet,
} from "../../shared/apiClient";
import { Badge } from "../../shared/components";
import { formatInr } from "../../shared/formatters";
import { navigate } from "../../shared/routes";
import { useOfflineStatus } from "../../shared/useOfflineStatus";

const MAX_RESUME_BYTES = 10 * 1024 * 1024;
const ALLOWED_EXTENSIONS = [".pdf", ".docx", ".txt", ".md"];
const INPUT_CLS = "mt-1 w-full rounded border border-slate-300 px-3 py-2 text-sm text-slate-900";
const parseCsvList = (raw: string) => raw.split(",").map((s) => s.trim()).filter(Boolean);

function FormField({ id, label, colSpan2 = false, children }: { id: string; label: string; colSpan2?: boolean; children: ReactNode }) {
  return (
    <div className={colSpan2 ? "col-span-2" : undefined}>
      <label htmlFor={id} className="block text-sm font-medium text-slate-800">{label}</label>
      {children}
    </div>
  );
}

export function ResumeUploadForm({ bullets: externalBullets, onUploaded }: { bullets?: ResumeBullet[]; onUploaded?: (bullets: ResumeBullet[]) => void }) {
  const [mode, setMode] = useState<"file" | "paste">("file");
  const [rawText, setRawText] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [localBullets, setLocalBullets] = useState<ResumeBullet[]>(externalBullets ?? []);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const onSuccess = (data: { bullets: ResumeBullet[] }) => { setErrorMessage(null); setLocalBullets(data.bullets); onUploaded?.(data.bullets); };
  const uploadFileMutation = useMutation({ mutationFn: uploadResumeFile, onSuccess, onError: (err) => setErrorMessage(extractErrorMessage(err, "Could not read your resume file.")) });
  const uploadTextMutation = useMutation({ mutationFn: uploadResumeText, onSuccess, onError: (err) => setErrorMessage(extractErrorMessage(err, "Could not parse pasted resume text.")) });
  const isUploading = uploadFileMutation.isPending || uploadTextMutation.isPending;
  const displayedBullets = externalBullets ?? localBullets;

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    setErrorMessage(null);
    if (file.size === 0) return setErrorMessage("Selected file is empty. Please choose a valid .pdf, .docx, .txt, or .md file.");
    if (file.size > MAX_RESUME_BYTES) return setErrorMessage("File exceeds the 10 MB limit. Please upload a smaller file or paste text.");
    if (!ALLOWED_EXTENSIONS.some((ext) => file.name.toLowerCase().endsWith(ext))) return setErrorMessage("Unsupported file type. Upload a .pdf, .docx, .txt, or .md file.");
    uploadFileMutation.mutate(file);
  }

  return (
    <section aria-labelledby="resume-upload-heading" className="rounded-lg border border-slate-200 bg-white p-5">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 id="resume-upload-heading" className="text-base font-semibold text-slate-900">1A. Extended Master Resume</h2>
          <p className="mt-1 text-xs text-slate-600">Upload a .pdf, .docx, .txt, or .md document or paste structured resume points.</p>
        </div>
        <div className="flex gap-2" role="group" aria-label="Resume input mode">
          {(["file", "paste"] as const).map((m) => (
            <button key={m} type="button" onClick={() => { setMode(m); setErrorMessage(null); }} className={`rounded px-3 py-1.5 text-xs font-medium ${mode === m ? "bg-blue-700 text-white" : "border border-slate-300 bg-white text-slate-800 hover:bg-slate-100"}`}>
              {m === "file" ? "Upload File" : "Paste Text"}
            </button>
          ))}
        </div>
      </div>
      {mode === "file" ? (
        <div className="mt-4">
          <label htmlFor="master-resume-file" className="block text-sm font-medium text-slate-800">Master Resume File</label>
          <input ref={fileInputRef} id="master-resume-file" type="file" accept=".pdf,.docx,.txt,.md" disabled={isUploading} onChange={handleFileChange} className="mt-1.5 block w-full rounded border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 file:mr-3 file:rounded file:border-0 file:bg-blue-700 file:px-3 file:py-1 file:text-xs file:font-semibold file:text-white hover:file:bg-blue-800" />
        </div>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); if (!rawText.trim()) return setErrorMessage("Please paste your resume points before saving."); setErrorMessage(null); uploadTextMutation.mutate(rawText.trim()); }} className="mt-4 space-y-3">
          <label htmlFor="master-resume-text" className="block text-sm font-medium text-slate-800">Paste Extended Resume Points</label>
          <textarea id="master-resume-text" rows={4} value={rawText} onChange={(e) => setRawText(e.target.value)} placeholder="Paste your experience, projects, education, and skills..." className={INPUT_CLS} />
          <button type="submit" disabled={isUploading} className="rounded bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60">Save Pasted Resume</button>
        </form>
      )}
      {isUploading ? <p role="status" className="mt-3 text-sm font-medium text-blue-800">Reading your resume points...</p> : null}
      {errorMessage ? (
        <div role="alert" className="mt-3 flex items-center justify-between gap-3 rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">
          <span>{errorMessage}</span>
          <button type="button" onClick={() => { setErrorMessage(null); if (fileInputRef.current) fileInputRef.current.value = ""; }} className="shrink-0 rounded border border-red-400 bg-white px-2.5 py-1 text-xs font-semibold text-red-900 hover:bg-red-100">Try another file</button>
        </div>
      ) : null}
      {displayedBullets.length > 0 ? (
        <div className="mt-4 border-t border-slate-200 pt-3">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-700">Parsed Resume Points ({displayedBullets.length})</p>
          <ul className="mt-2 max-h-48 space-y-2 overflow-y-auto">
            {displayedBullets.map((b) => (
              <li key={b.id} className="rounded border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-800">
                <div className="flex items-center justify-between gap-2"><span className="font-semibold text-slate-900">{b.org_or_title}</span><Badge variant="info">{b.section_type}</Badge></div>
                <p className="mt-1 text-slate-700">{b.content_text}</p>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}

interface PrefDraft {
  fullName: string; email: string; phone: string; targetTitles: string; cities: string;
  remoteIndia: boolean; experienceLevel: ExperienceLevel; minSalary: string; exclusions: string;
}

export function PreferencesForm({ initialProfile, onSaved }: { initialProfile?: MasterProfile | null; onSaved?: (res: ProfileResponse) => void }) {
  const [draft, setDraft] = useState<Partial<PrefDraft>>({});
  const [validationError, setValidationError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  const values: PrefDraft = {
    fullName: draft.fullName ?? initialProfile?.full_name ?? "",
    email: draft.email ?? initialProfile?.email ?? "",
    phone: draft.phone ?? initialProfile?.phone ?? "",
    targetTitles: draft.targetTitles ?? (initialProfile?.target_titles.join(", ") ?? ""),
    cities: draft.cities ?? (initialProfile?.preferred_locations.cities.join(", ") ?? ""),
    remoteIndia: draft.remoteIndia ?? (initialProfile?.preferred_locations.remote_india ?? true),
    experienceLevel: draft.experienceLevel ?? (initialProfile?.experience_level ?? "Mid"),
    minSalary: draft.minSalary ?? (initialProfile?.min_salary_inr != null ? String(initialProfile.min_salary_inr) : ""),
    exclusions: draft.exclusions ?? (initialProfile?.exclusions.join(", ") ?? ""),
  };
  const setField = <K extends keyof PrefDraft>(key: K, value: PrefDraft[K]) => setDraft((prev) => ({ ...prev, [key]: value }));

  const saveMutation = useMutation({
    mutationFn: updateProfile,
    onSuccess: (data) => { setValidationError(null); setSavedNotice("Preferences saved."); onSaved?.(data); },
    onError: (err) => { setSavedNotice(null); setValidationError(extractErrorMessage(err, "Could not save profile preferences.")); },
  });
  const parsedSalary = values.minSalary.trim() && !Number.isNaN(Number(values.minSalary)) ? Number(values.minSalary) : null;

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setSavedNotice(null);
    const titles = parseCsvList(values.targetTitles);
    const cities = parseCsvList(values.cities);
    const exclusions = parseCsvList(values.exclusions);
    if (!values.fullName.trim()) return setValidationError("Full name is required.");
    if (!values.email.trim()) return setValidationError("Email address is required.");
    if (titles.length === 0 || titles.length > 10) return setValidationError("Enter between 1 and 10 target job titles.");
    if (cities.length === 0 && !values.remoteIndia) return setValidationError("Enter at least one India city or enable Remote (India).");
    if (exclusions.length > 50) return setValidationError("Enter at most 50 exclusion terms.");
    let minSalaryInr: number | null = null;
    if (values.minSalary.trim() !== "") {
      const parsed = Number(values.minSalary.trim());
      if (!Number.isInteger(parsed) || parsed < 0) return setValidationError("Minimum annual salary must be a non-negative integer in INR.");
      minSalaryInr = parsed;
    }
    setValidationError(null);
    saveMutation.mutate({
      full_name: values.fullName.trim(), email: values.email.trim(), phone: values.phone.trim() || null,
      target_titles: titles, preferred_locations: { cities, remote_india: values.remoteIndia },
      experience_level: values.experienceLevel, min_salary_inr: minSalaryInr, exclusions,
    });
  }

  return (
    <section aria-labelledby="preferences-heading" className="rounded-lg border border-slate-200 bg-white p-5">
      <h2 id="preferences-heading" className="text-base font-semibold text-slate-900">1B. India Job Search Preferences</h2>
      <p className="mt-1 text-xs text-slate-600">Your preferences stay intact even if a resume upload fails.</p>
      <form onSubmit={handleSubmit} className="mt-4 grid grid-cols-2 gap-4">
        <FormField id="pref-full-name" label="Full Name"><input id="pref-full-name" type="text" value={values.fullName} onChange={(e) => setField("fullName", e.target.value)} className={INPUT_CLS} /></FormField>
        <FormField id="pref-email" label="Email Address"><input id="pref-email" type="email" value={values.email} onChange={(e) => setField("email", e.target.value)} className={INPUT_CLS} /></FormField>
        <FormField id="pref-phone" label="Phone (optional)"><input id="pref-phone" type="text" value={values.phone} onChange={(e) => setField("phone", e.target.value)} className={INPUT_CLS} /></FormField>
        <FormField id="pref-exp-level" label="Experience Level">
          <select id="pref-exp-level" value={values.experienceLevel} onChange={(e) => setField("experienceLevel", e.target.value as ExperienceLevel)} className={`${INPUT_CLS} bg-white`}>
            {(["Entry", "Mid", "Senior", "Lead"] as const).map((lvl) => <option key={lvl} value={lvl}>{lvl}</option>)}
          </select>
        </FormField>
        <FormField id="pref-target-titles" label="Target Job Titles (comma-separated)" colSpan2><input id="pref-target-titles" type="text" value={values.targetTitles} onChange={(e) => setField("targetTitles", e.target.value)} placeholder="Backend Engineer, Staff Software Engineer" className={INPUT_CLS} /></FormField>
        <FormField id="pref-cities" label="Preferred India Cities (comma-separated)"><input id="pref-cities" type="text" value={values.cities} onChange={(e) => setField("cities", e.target.value)} placeholder="Bengaluru, Hyderabad" className={INPUT_CLS} /></FormField>
        <FormField id="pref-min-salary" label="Minimum Annual Salary (INR, optional)">
          <input id="pref-min-salary" type="number" min={0} value={values.minSalary} onChange={(e) => setField("minSalary", e.target.value)} placeholder="2500000" className={INPUT_CLS} />
          {parsedSalary !== null && parsedSalary >= 0 ? <p className="mt-1 text-xs text-slate-600">{formatInr(parsedSalary)} / year</p> : null}
        </FormField>
        <FormField id="pref-exclusions" label="Exclusions (keywords or companies, comma-separated)" colSpan2><input id="pref-exclusions" type="text" value={values.exclusions} onChange={(e) => setField("exclusions", e.target.value)} placeholder="PHP, Intern" className={INPUT_CLS} /></FormField>
        <div className="col-span-2 flex items-center gap-2">
          <input id="pref-remote-india" type="checkbox" checked={values.remoteIndia} onChange={(e) => setField("remoteIndia", e.target.checked)} className="h-4 w-4 rounded border-slate-300" />
          <label htmlFor="pref-remote-india" className="text-sm font-medium text-slate-800">Include Remote (India) openings</label>
        </div>
        {validationError ? <div role="alert" className="col-span-2 rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">{validationError}</div> : null}
        {savedNotice ? <div role="status" className="col-span-2 rounded border border-emerald-300 bg-emerald-50 px-3 py-2 text-sm text-emerald-900">{savedNotice}</div> : null}
        <div className="col-span-2"><button type="submit" disabled={saveMutation.isPending} className="rounded bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60">{saveMutation.isPending ? "Saving Preferences..." : "Save Profile & Preferences"}</button></div>
      </form>
    </section>
  );
}

export function SetupWizard() {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [uploadedBullets, setUploadedBullets] = useState<ResumeBullet[] | null>(null);
  const [updatedProfile, setUpdatedProfile] = useState<MasterProfile | null>(null);
  const [sourceType, setSourceType] = useState<JobSourceType>("greenhouse");
  const [companyName, setCompanyName] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [sources, setSources] = useState<JobSource[]>([]);
  const [sourceError, setSourceError] = useState<string | null>(null);
  const [adapterType, setAdapterType] = useState<"imap" | "gmail_oauth">("imap");
  const [emailAddress, setEmailAddress] = useState("");
  const [imapHost, setImapHost] = useState("");
  const [emailConnection, setEmailConnection] = useState<EmailConnection | null>(null);
  const [emailNotice, setEmailNotice] = useState<string | null>(null);
  const { isOffline } = useOfflineStatus();

  const initialProfileQuery = useQuery({ queryKey: ["profile"], queryFn: fetchProfile, retry: false });
  const savedProfile = updatedProfile ?? initialProfileQuery.data?.profile ?? null;
  const bullets = uploadedBullets ?? initialProfileQuery.data?.bullets ?? [];

  const addSourceMutation = useMutation({
    mutationFn: createJobSource,
    onSuccess: (created) => { setSourceError(null); setSources((prev) => [...prev, created]); setCompanyName(""); setSourceUrl(""); },
    onError: (err) => setSourceError(`NeedsAttention: ${extractErrorMessage(err, "This link could not be reached—check the address or pause this source.")}`),
  });
  const emailMutation = useMutation({
    mutationFn: saveEmailConnection,
    onSuccess: (conn) => { setEmailConnection(conn); setEmailNotice(null); },
    onError: (err) => setEmailNotice(`${extractErrorMessage(err, "Email verification failed.")} Application tracking will work in manual-only mode until email is connected.`),
  });

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between border-b border-slate-200 pb-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Workspace Setup Wizard</h1>
          <p className="mt-1 text-sm text-slate-600">Configure your master resume, India job search preferences, watched sources, and optional read-only email tracking.</p>
        </div>
        <div className="flex gap-2" role="tablist" aria-label="Setup steps">
          {([{ id: 1, label: "1. Profile & Resume" }, { id: 2, label: "2. Job Sources" }, { id: 3, label: "3. Email Tracking" }] as const).map((tab) => (
            <button key={tab.id} type="button" role="tab" aria-selected={step === tab.id} onClick={() => setStep(tab.id)} className={`rounded-md px-3 py-2 text-xs font-semibold ${step === tab.id ? "bg-blue-700 text-white" : "border border-slate-300 bg-white text-slate-800 hover:bg-slate-100"}`}>
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {savedProfile !== null && bullets.length > 0 ? (
        <div role="status" className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-950">
          <span className="font-semibold">Profile Ready</span> — {bullets.length} resume bullet points and preferences for {savedProfile.full_name} are saved.
        </div>
      ) : null}

      {step === 1 ? (
        <div className="space-y-6">
          <ResumeUploadForm bullets={bullets} onUploaded={setUploadedBullets} />
          <PreferencesForm initialProfile={savedProfile} onSaved={(res) => { setUpdatedProfile(res.profile); if (res.bullets.length > 0) setUploadedBullets(res.bullets); }} />
          <div className="flex justify-end"><button type="button" onClick={() => setStep(2)} className="rounded bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800">Continue to Job Sources</button></div>
        </div>
      ) : step === 2 ? (
        <section aria-labelledby="sources-step-heading" className="rounded-lg border border-slate-200 bg-white p-6">
          <h2 id="sources-step-heading" className="text-lg font-semibold text-slate-900">Step 2: Initial Watched Job Sources</h2>
          <p className="mt-1 text-sm text-slate-600">Add up to 50 company career pages, ATS boards, or Apify LinkedIn/Naukri feeds.</p>
          <form onSubmit={(e) => { e.preventDefault(); if (!companyName.trim() || !sourceUrl.trim()) return setSourceError("NeedsAttention: Company name and source URL are required."); setSourceError(null); addSourceMutation.mutate({ source_type: sourceType, company_name: companyName.trim(), source_url: sourceUrl.trim() }); }} className="mt-4 grid grid-cols-3 gap-3">
            <FormField id="source-type" label="Source Type">
              <select id="source-type" value={sourceType} onChange={(e) => setSourceType(e.target.value as JobSourceType)} className={`${INPUT_CLS} bg-white`}>
                <option value="greenhouse">Greenhouse</option><option value="lever">Lever</option><option value="ashby">Ashby</option>
                <option value="career_page">Company Career Page</option><option value="apify_linkedin">LinkedIn (Apify)</option><option value="apify_naukri">Naukri (Apify)</option>
              </select>
            </FormField>
            <FormField id="source-company" label="Company Name"><input id="source-company" type="text" value={companyName} onChange={(e) => setCompanyName(e.target.value)} placeholder="Razorpay" className={INPUT_CLS} /></FormField>
            <FormField id="source-url" label="Source URL"><input id="source-url" type="url" value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} placeholder="https://boards.greenhouse.io/razorpay" className={INPUT_CLS} /></FormField>
            <div className="col-span-3"><button type="submit" disabled={addSourceMutation.isPending || isOffline} className="rounded bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60">{addSourceMutation.isPending ? "Checking source link..." : "Add Job Source"}</button></div>
          </form>
          {sourceError ? <div role="alert" className="mt-4 rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">{sourceError}</div> : null}
          {sources.length > 0 ? (
            <ul className="mt-4 space-y-2">
              {sources.map((src) => (
                <li key={src.id} className="flex items-center justify-between rounded border border-slate-200 bg-slate-50 px-3 py-2 text-sm">
                  <div><span className="font-semibold text-slate-900">{src.company_name}</span><span className="ml-2 text-xs text-slate-600">{src.source_url}</span></div>
                  <Badge variant={src.status === "Active" ? "success" : src.status === "NeedsAttention" ? "error" : "warning"}>{src.status}</Badge>
                </li>
              ))}
            </ul>
          ) : null}
          <div className="mt-6 flex justify-between">
            <button type="button" onClick={() => setStep(1)} className="rounded border border-slate-300 px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-100">Back</button>
            <button type="button" onClick={() => setStep(3)} className="rounded bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800">Continue to Email Tracking</button>
          </div>
        </section>
      ) : (
        <section aria-labelledby="email-step-heading" className="rounded-lg border border-slate-200 bg-white p-6">
          <h2 id="email-step-heading" className="text-lg font-semibold text-slate-900">Step 3: Optional Read-Only Email Connection</h2>
          <p className="mt-1 text-sm text-slate-600">Strictly read-only inbox scanning for interview/offer replies. You can skip and use manual-only tracking anytime.</p>
          <form onSubmit={(e) => { e.preventDefault(); if (!emailAddress.trim()) return setEmailNotice("Enter an email address or choose Skip for manual-only tracking."); setEmailNotice(null); emailMutation.mutate({ adapter_type: adapterType, email_address: emailAddress.trim(), imap_host: adapterType === "imap" && imapHost.trim() ? imapHost.trim() : null }); }} className="mt-4 grid grid-cols-2 gap-4">
            <FormField id="email-adapter-type" label="Email Provider">
              <select id="email-adapter-type" value={adapterType} onChange={(e) => setAdapterType(e.target.value as "imap" | "gmail_oauth")} className={`${INPUT_CLS} bg-white`}>
                <option value="imap">Read-Only IMAP</option><option value="gmail_oauth">Gmail Read-Only OAuth</option>
              </select>
            </FormField>
            <FormField id="email-address" label="Email Address"><input id="email-address" type="email" value={emailAddress} onChange={(e) => setEmailAddress(e.target.value)} placeholder="seeker@example.com" className={INPUT_CLS} /></FormField>
            {adapterType === "imap" ? <FormField id="imap-host" label="IMAP Host (optional)" colSpan2><input id="imap-host" type="text" value={imapHost} onChange={(e) => setImapHost(e.target.value)} placeholder="imap.gmail.com" className={INPUT_CLS} /></FormField> : null}
            <div className="col-span-2 flex items-center gap-3">
              <button type="submit" disabled={emailMutation.isPending || isOffline} className="rounded bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60">{emailMutation.isPending ? "Verifying Read-Only Access..." : "Connect Read-Only Email"}</button>
              <button type="button" onClick={() => setEmailNotice("Manual-only tracking selected. You can connect read-only email later.")} className="rounded border border-slate-300 px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-100">Skip (Manual-Only Mode)</button>
            </div>
          </form>
          {emailConnection?.status === "Connected" ? <div role="status" className="mt-4 rounded border border-emerald-300 bg-emerald-50 px-3 py-2 text-sm font-semibold text-emerald-950">Email Tracking Connected ({emailConnection.email_address})</div> : null}
          {emailNotice ? <div role="status" className="mt-4 rounded border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-950">{emailNotice}</div> : null}
          <div className="mt-6 flex justify-between">
            <button type="button" onClick={() => setStep(2)} className="rounded border border-slate-300 px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-100">Back</button>
            <button type="button" onClick={() => navigate("/feed")} className="rounded bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800">Finish & Go to Daily Feed</button>
          </div>
        </section>
      )}
    </div>
  );
}
