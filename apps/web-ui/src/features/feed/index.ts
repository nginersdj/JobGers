import { createElement } from "react";
import { navigate, usePathname } from "../../shared/routes";
import { ArchiveView } from "./ArchiveView";
import { DailyFeedPage } from "./DailyFeedPage";
import { FetchProgressBanner } from "./FetchProgressBanner";
import { JobCard } from "./JobCard";
import { JobSourcesPage } from "./JobSourcesPage";
import { SourceFormModal } from "./SourceFormModal";

export * from "./api";
export { ArchiveView, DailyFeedPage, FetchProgressBanner, JobCard, JobSourcesPage, SourceFormModal };

const FEED_TABS = [
  { path: "/feed", label: "Daily Feed" },
  { path: "/feed/approved", label: "Approved — Ready to Prepare" },
  { path: "/feed/archive", label: "Archived & Skipped" },
  { path: "/feed/sources", label: "Job Sources" },
] as const;

export function FeedWorkspace() {
  const pathname = usePathname();
  const normalizedPath = pathname === "/" ? "/feed" : pathname;

  const activeContent =
    normalizedPath === "/feed/sources"
      ? createElement(JobSourcesPage)
      : normalizedPath === "/feed/archive"
        ? createElement(ArchiveView)
        : normalizedPath === "/feed/approved"
          ? createElement(DailyFeedPage, { key: "approved", view: "approved" })
          : createElement(DailyFeedPage, { key: "feed", view: "feed" });

  return createElement(
    "div",
    { className: "space-y-6" },
    createElement(
      "div",
      { className: "border-b border-slate-200 pb-3" },
      createElement("h1", { className: "text-2xl font-bold tracking-tight text-slate-900" }, "Job Discovery & Feed"),
      createElement(
        "nav",
        { "aria-label": "Feed workspace sections", role: "tablist", className: "mt-4 flex flex-wrap gap-2" },
        FEED_TABS.map((tab) => {
          const isActive = normalizedPath === tab.path;
          return createElement(
            "button",
            {
              key: tab.path,
              type: "button",
              role: "tab",
              "aria-selected": isActive,
              "aria-current": isActive ? "page" : undefined,
              onClick: () => navigate(tab.path),
              className: `rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                isActive
                  ? "bg-blue-700 text-white"
                  : "border border-slate-300 bg-white text-slate-800 hover:bg-slate-100"
              }`,
            },
            tab.label,
          );
        }),
      ),
    ),
    activeContent,
  );
}

export default FeedWorkspace;
