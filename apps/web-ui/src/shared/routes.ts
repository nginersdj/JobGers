import { lazy, useSyncExternalStore, type ComponentType, type LazyExoticComponent } from "react";

export const FEATURE_FLAGS = {
  outreachEnabled: import.meta.env.VITE_FEATURE_OUTREACH_ENABLED === "true",
  insightsEnabled: import.meta.env.VITE_FEATURE_INSIGHTS_ENABLED === "true",
} as const;

export type FeatureSlotName = "feed" | "pack" | "tracker" | "outreach" | "insights";

const featureModules = import.meta.glob<{ default: ComponentType }>("../features/*/index.{ts,tsx}");
const lazySlotCache = new Map<FeatureSlotName, LazyExoticComponent<ComponentType>>();

/**
 * Resolve a Wave 7 / Wave 10 feature slot lazily without hard-coding static imports.
 * Returns null until that feature folder provides index.ts or index.tsx.
 */
export function resolveFeatureSlot(slot: FeatureSlotName): LazyExoticComponent<ComponentType> | null {
  const cached = lazySlotCache.get(slot);
  if (cached) {
    return cached;
  }
  const loader =
    featureModules[`../features/${slot}/index.tsx`] ??
    featureModules[`../features/${slot}/index.ts`];
  if (!loader) {
    return null;
  }
  const component = lazy(loader);
  lazySlotCache.set(slot, component);
  return component;
}

export function navigate(path: string): void {
  if (typeof window === "undefined") {
    return;
  }
  if (window.location.pathname !== path) {
    window.history.pushState({}, "", path);
  }
  window.dispatchEvent(new PopStateEvent("popstate"));
}

function subscribeLocation(callback: () => void): () => void {
  if (typeof window === "undefined") {
    return () => {};
  }
  window.addEventListener("popstate", callback);
  return () => {
    window.removeEventListener("popstate", callback);
  };
}

function getLocationSnapshot(): string {
  if (typeof window === "undefined") {
    return "/";
  }
  return window.location.pathname;
}

export function usePathname(): string {
  return useSyncExternalStore(subscribeLocation, getLocationSnapshot, () => "/");
}
