import { navigate } from "../../shared/routes";
import type { EmailConnection } from "./api";

export interface EmailReconnectBannerProps {
  connection?: EmailConnection | null;
  authExpiredError?: boolean;
}

export function EmailReconnectBanner({
  connection,
  authExpiredError = false,
}: EmailReconnectBannerProps) {
  const isExpired = authExpiredError || connection?.status === "Expired";

  if (isExpired) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-950"
      >
        <div>
          <p className="font-semibold">Email connection expired</p>
          <p className="text-xs text-red-900">
            Your read-only email token has expired. Reconnect your inbox to resume automatic
            application status updates. You can still view and edit all tracked applications.
          </p>
        </div>
        <button
          type="button"
          onClick={() => navigate("/settings")}
          className="rounded-md bg-red-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-800"
        >
          Reconnect Email
        </button>
      </div>
    );
  }

  if (connection?.status === "Disconnected") {
    return (
      <div
        role="status"
        className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
      >
        <p className="font-medium">
          Email not connected—connect read-only email access to track responses automatically.
        </p>
        <button
          type="button"
          onClick={() => navigate("/settings")}
          className="rounded-md border border-amber-400 bg-white px-3 py-1.5 text-xs font-semibold text-amber-950 hover:bg-amber-100"
        >
          Connect Email
        </button>
      </div>
    );
  }

  return null;
}
