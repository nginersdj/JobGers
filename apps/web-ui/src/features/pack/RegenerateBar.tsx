import { useState, type FormEvent } from "react";

export const MAX_GUIDANCE_CHARS = 300;

export interface RegenerateBarProps {
  versionNum: number;
  hasPack: boolean;
  isOffline: boolean;
  isRegenerating: boolean;
  isReverting: boolean;
  errorMessage: string | null;
  onRegenerate: (guidance: string) => void;
  onRevert: () => void;
}

export function RegenerateBar({
  versionNum,
  hasPack,
  isOffline,
  isRegenerating,
  isReverting,
  errorMessage,
  onRegenerate,
  onRevert,
}: RegenerateBarProps) {
  const [guidance, setGuidance] = useState("");
  const isBusy = isRegenerating || isReverting;
  const canRegenerate = hasPack && !isOffline && !isBusy && guidance.trim().length > 0;
  const canRevert = hasPack && versionNum > 1 && !isBusy;

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = guidance.trim();
    if (!trimmed || !canRegenerate) {
      return;
    }
    onRegenerate(trimmed);
  };

  return (
    <section
      aria-label="Regenerate or revert application pack"
      className="rounded-lg border border-slate-200 bg-white p-4 shadow-xs"
    >
      <form onSubmit={handleSubmit} className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="flex-1">
          <div className="flex items-center justify-between">
            <label
              htmlFor="regenerate-guidance-input"
              className="block text-sm font-medium text-slate-900"
            >
              Regeneration Guidance (Optional tailoring prompt)
            </label>
            <span
              aria-live="polite"
              className="text-xs font-medium text-slate-600"
            >
              {guidance.length}/{MAX_GUIDANCE_CHARS}
            </span>
          </div>
          <input
            id="regenerate-guidance-input"
            type="text"
            maxLength={MAX_GUIDANCE_CHARS}
            value={guidance}
            onChange={(event) => setGuidance(event.target.value.slice(0, MAX_GUIDANCE_CHARS))}
            disabled={!hasPack || isBusy}
            placeholder="e.g., Emphasize distributed systems and Kafka metrics from my last role"
            className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-xs focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20 disabled:bg-slate-100 disabled:text-slate-500"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="submit"
            disabled={!canRegenerate}
            className="rounded-md bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isRegenerating ? "Regenerating..." : "Regenerate"}
          </button>

          <button
            type="button"
            onClick={onRevert}
            disabled={!canRevert}
            className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isReverting
              ? "Reverting..."
              : `Revert to v${Math.max(1, versionNum - 1)}`}
          </button>
        </div>
      </form>

      {errorMessage ? (
        <div
          role="alert"
          className="mt-3 rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900"
        >
          {errorMessage}
        </div>
      ) : null}
    </section>
  );
}
