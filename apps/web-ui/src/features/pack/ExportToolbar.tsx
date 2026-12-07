import { useEffect, useRef, useState } from "react";

export interface PdfExportError {
  message: string;
  texSource?: string;
}

export interface ExportToolbarProps {
  hasPack: boolean;
  isExportingPdf: boolean;
  pdfError: PdfExportError | null;
  resumeTexSource: string;
  coverLetterText: string;
  recommendedSkills: string[];
  fileSlug?: string;
  onDownloadPdf: () => void;
  onDismissPdfError?: () => void;
}

type CopyTarget = "cover-letter" | "skills" | "plain-text" | null;

export function triggerTextDownload(filename: string, content: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export function ExportToolbar({
  hasPack,
  isExportingPdf,
  pdfError,
  resumeTexSource,
  coverLetterText,
  recommendedSkills,
  fileSlug = "application-pack",
  onDownloadPdf,
  onDismissPdfError,
}: ExportToolbarProps) {
  const [copiedTarget, setCopiedTarget] = useState<CopyTarget>(null);
  const [clipboardError, setClipboardError] = useState<string | null>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  const markCopied = (target: Exclude<CopyTarget, null>) => {
    setCopiedTarget(target);
    setClipboardError(null);
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
    }
    timerRef.current = window.setTimeout(() => {
      setCopiedTarget(null);
      timerRef.current = null;
    }, 2000);
  };

  const handleCopyText = async (target: Exclude<CopyTarget, null>, text: string) => {
    try {
      if (typeof navigator === "undefined" || !navigator.clipboard?.writeText) {
        throw new Error("Clipboard API unavailable");
      }
      await navigator.clipboard.writeText(text);
      markCopied(target);
    } catch {
      setClipboardError("Could not copy to clipboard. Please copy manually from the editor.");
    }
  };

  const fallbackTexSource = pdfError?.texSource ?? resumeTexSource;

  return (
    <section
      aria-label="Export and copy actions"
      className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 shadow-xs"
    >
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={onDownloadPdf}
          disabled={!hasPack || isExportingPdf}
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isExportingPdf ? "Compiling PDF..." : "Download Resume PDF"}
        </button>

        <button
          type="button"
          onClick={() =>
            triggerTextDownload(
              `${fileSlug}-cover-letter.txt`,
              coverLetterText,
              "text/plain;charset=utf-8",
            )
          }
          disabled={!hasPack}
          className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Download Cover Letter (.txt)
        </button>

        <button
          type="button"
          onClick={() => void handleCopyText("cover-letter", coverLetterText)}
          disabled={!hasPack}
          className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {copiedTarget === "cover-letter" ? "Copied!" : "Copy Cover Letter"}
        </button>

        <button
          type="button"
          onClick={() => void handleCopyText("skills", recommendedSkills.join(", "))}
          disabled={!hasPack}
          className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {copiedTarget === "skills" ? "Copied!" : "Copy Skills"}
        </button>
      </div>

      {clipboardError ? (
        <div
          role="alert"
          className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950"
        >
          {clipboardError}
        </div>
      ) : null}

      {pdfError ? (
        <div
          role="alert"
          className="rounded-md border border-red-300 bg-red-50 p-4 text-sm text-red-950"
        >
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="font-semibold">PDF compilation failed</p>
              <p className="mt-1 text-xs text-red-900">{pdfError.message}</p>
            </div>
            {onDismissPdfError ? (
              <button
                type="button"
                onClick={onDismissPdfError}
                className="rounded px-2 py-1 text-xs font-medium text-red-900 hover:bg-red-100"
              >
                Dismiss
              </button>
            ) : null}
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() =>
                triggerTextDownload(
                  `${fileSlug}-resume.tex`,
                  fallbackTexSource,
                  "application/x-tex;charset=utf-8",
                )
              }
              className="rounded-md border border-red-400 bg-white px-3 py-1.5 text-xs font-semibold text-red-950 hover:bg-red-100"
            >
              Download .tex Source
            </button>

            <button
              type="button"
              onClick={() => void handleCopyText("plain-text", fallbackTexSource)}
              className="rounded-md border border-red-400 bg-white px-3 py-1.5 text-xs font-semibold text-red-950 hover:bg-red-100"
            >
              {copiedTarget === "plain-text" ? "Copied!" : "Copy Plain Text"}
            </button>
          </div>
        </div>
      ) : null}
    </section>
  );
}
