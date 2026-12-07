import { useState } from "react";
import { ApiError, extractErrorMessage } from "../../shared/apiClient";
import { Badge } from "../../shared/components";
import { formatIstDateTime } from "../../shared/formatters";
import { useOfflineStatus } from "../../shared/useOfflineStatus";
import { AmbiguousEmailDrawer } from "./AmbiguousEmailDrawer";
import { ApplicationDetailDrawer } from "./ApplicationDetailDrawer";
import { EmailReconnectBanner } from "./EmailReconnectBanner";
import { ManualApplicationModal } from "./ManualApplicationModal";
import {
  APPLICATION_STATUSES,
  STATUS_BADGE_VARIANTS,
  exportApplications,
  triggerBlobDownload,
  useAmbiguousEmailsQuery,
  useApplicationsQuery,
  useEmailConnectionQuery,
  useTriggerEmailCheckMutation,
  type ApplicationStatus,
  type EmailCheckSummary,
  type ExportFormat,
} from "./api";

export function TrackerPage() {
  const { isOffline } = useOfflineStatus();

  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<ApplicationStatus | "">("");
  const [selectedAppId, setSelectedAppId] = useState<string | null>(null);
  const [manualModalOpen, setManualModalOpen] = useState(false);
  const [ambiguousDrawerOpen, setAmbiguousDrawerOpen] = useState(false);

  const [authExpiredError, setAuthExpiredError] = useState(false);
  const [checkSummary, setCheckSummary] = useState<EmailCheckSummary | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);
  const [exportingFormat, setExportingFormat] = useState<ExportFormat | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);

  const applicationsQuery = useApplicationsQuery({
    status: statusFilter,
    q: searchQuery,
  });
  const emailConnectionQuery = useEmailConnectionQuery();
  const ambiguousQuery = useAmbiguousEmailsQuery();
  const checkEmailsMutation = useTriggerEmailCheckMutation();

  const rawApplications = applicationsQuery.data?.items ?? [];
  const filteredApplications = rawApplications.filter((app) => {
    if (statusFilter && app.status !== statusFilter) {
      return false;
    }
    const needle = searchQuery.trim().toLowerCase();
    if (needle) {
      const hay = `${app.company} ${app.role_title} ${app.notes ?? ""}`.toLowerCase();
      if (!hay.includes(needle)) {
        return false;
      }
    }
    return true;
  });

  const selectedApplication =
    rawApplications.find((app) => app.id === selectedAppId) ?? null;

  const ambiguousEvents = ambiguousQuery.data?.items ?? [];
  const needsReviewCount = ambiguousEvents.filter(
    (ev) => ev.match_status === "NeedsReview",
  ).length;

  async function handleCheckEmails() {
    setCheckError(null);
    setCheckSummary(null);
    try {
      const summary = await checkEmailsMutation.mutateAsync();
      setAuthExpiredError(false);
      setCheckSummary(summary);
    } catch (err) {
      if (
        err instanceof ApiError &&
        (err.status === 401 || err.errorCode === "EMAIL_AUTH_EXPIRED")
      ) {
        setAuthExpiredError(true);
      } else {
        setCheckError(extractErrorMessage(err, "Failed to check emails."));
      }
    }
  }

  async function handleExport(format: ExportFormat) {
    setExportError(null);
    setExportingFormat(format);
    try {
      const { blob, filename } = await exportApplications(format);
      triggerBlobDownload(blob, filename);
    } catch (err) {
      setExportError(extractErrorMessage(err, `Failed to export .${format} spreadsheet.`));
    } finally {
      setExportingFormat(null);
    }
  }

  const hasActiveFilters = Boolean(searchQuery.trim() || statusFilter);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Application Tracker
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Track every role independently, review ambiguous company emails, and export your
            pipeline.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={isOffline || checkEmailsMutation.isPending}
            onClick={() => void handleCheckEmails()}
            className="rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {checkEmailsMutation.isPending
              ? "Checking recent emails for application updates..."
              : "Check Emails"}
          </button>

          <button
            type="button"
            onClick={() => setAmbiguousDrawerOpen(true)}
            className="inline-flex items-center gap-2 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50"
          >
            <span>Needs Your Review</span>
            <Badge variant={needsReviewCount > 0 ? "warning" : "default"}>
              {needsReviewCount}
            </Badge>
          </button>

          <button
            type="button"
            onClick={() => setManualModalOpen(true)}
            className="rounded-md bg-blue-700 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-800"
          >
            + Log External Application
          </button>

          <div
            role="group"
            aria-label="Export Spreadsheet"
            className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white p-0.5"
          >
            <button
              type="button"
              disabled={exportingFormat !== null}
              onClick={() => void handleExport("xlsx")}
              className="rounded px-2.5 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50"
            >
              {exportingFormat === "xlsx" ? "Exporting..." : "Export .xlsx"}
            </button>
            <button
              type="button"
              disabled={exportingFormat !== null}
              onClick={() => void handleExport("csv")}
              className="rounded px-2.5 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50"
            >
              {exportingFormat === "csv" ? "Exporting..." : "Export .csv"}
            </button>
          </div>
        </div>
      </div>

      {isOffline ? (
        <p className="text-xs font-medium text-amber-800">
          Offline mode: Check Emails is paused, while viewing, searching, logging, editing, and
          deleting applications remain available.
        </p>
      ) : null}

      <EmailReconnectBanner
        connection={emailConnectionQuery.data}
        authExpiredError={authExpiredError}
      />

      {checkSummary ? (
        <div
          role="status"
          className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-950"
        >
          Email check complete: {checkSummary.auto_updated} auto-updated,{" "}
          {checkSummary.ambiguous_flagged} flagged for review, {checkSummary.ignored} ignored.
        </div>
      ) : null}

      {checkError ? (
        <div
          role="alert"
          className="rounded-lg border border-red-300 bg-red-50 px-4 py-2.5 text-xs font-medium text-red-900"
        >
          {checkError}
        </div>
      ) : null}

      {exportError ? (
        <div
          role="alert"
          className="rounded-lg border border-red-300 bg-red-50 px-4 py-2.5 text-xs font-medium text-red-900"
        >
          {exportError}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-4">
        <input
          type="search"
          aria-label="Search applications"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search by company, role, or notes..."
          className="min-w-64 flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
        />
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as ApplicationStatus | "")}
          className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
        >
          <option value="">All Statuses</option>
          {APPLICATION_STATUSES.map((statusOption) => (
            <option key={statusOption} value={statusOption}>
              {statusOption}
            </option>
          ))}
        </select>
      </div>

      {applicationsQuery.isLoading ? (
        <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
          Loading tracked applications...
        </div>
      ) : applicationsQuery.isError ? (
        <div
          role="alert"
          className="rounded-lg border border-red-300 bg-red-50 p-4 text-sm text-red-900"
        >
          {extractErrorMessage(applicationsQuery.error, "Failed to load tracked applications.")}
        </div>
      ) : filteredApplications.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-600">
          {hasActiveFilters
            ? "No tracked applications match your current search or status filter."
            : "No tracked applications yet—mark an approved job as Applied after submitting to start tracking."}
        </div>
      ) : (
        <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
          <table className="w-full border-collapse text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
              <tr>
                <th className="px-4 py-3">Company</th>
                <th className="px-4 py-3">Role Title</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Applied</th>
                <th className="px-4 py-3">Last Update</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {filteredApplications.map((app) => (
                <tr
                  key={app.id}
                  onClick={() => setSelectedAppId(app.id)}
                  className="cursor-pointer transition-colors hover:bg-slate-50"
                >
                  <td className="px-4 py-3 font-semibold text-slate-900">{app.company}</td>
                  <td className="px-4 py-3 font-medium text-slate-800">{app.role_title}</td>
                  <td className="px-4 py-3">
                    <Badge variant={STATUS_BADGE_VARIANTS[app.status]}>{app.status}</Badge>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-600">
                    {formatIstDateTime(app.applied_at)}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-600">
                    {formatIstDateTime(app.last_status_change_at)}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setSelectedAppId(app.id);
                      }}
                      className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-100"
                    >
                      Details
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <ManualApplicationModal open={manualModalOpen} onOpenChange={setManualModalOpen} />

      <ApplicationDetailDrawer
        application={selectedApplication}
        open={Boolean(selectedApplication)}
        onOpenChange={(nextOpen) => {
          if (!nextOpen) {
            setSelectedAppId(null);
          }
        }}
        onDeleted={(deletedId) => {
          if (selectedAppId === deletedId) {
            setSelectedAppId(null);
          }
        }}
      />

      <AmbiguousEmailDrawer
        open={ambiguousDrawerOpen}
        onOpenChange={setAmbiguousDrawerOpen}
        events={ambiguousEvents}
        applications={rawApplications}
      />
    </div>
  );
}
