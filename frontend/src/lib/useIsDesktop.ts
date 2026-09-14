import { useSyncExternalStore } from "react";

const QUERY = "(min-width: 768px)"; // Tailwind's `md` breakpoint

function subscribe(callback: () => void) {
  const mq = window.matchMedia(QUERY);
  mq.addEventListener("change", callback);
  return () => mq.removeEventListener("change", callback);
}

function getSnapshot(): boolean {
  return window.matchMedia(QUERY).matches;
}

/** Server/first-paint value. Defaults to desktop — the alternative
 * (defaulting to mobile) would flash a "Filters" button + drawer on every
 * desktop load before hydration settles on the real value. */
function getServerSnapshot(): boolean {
  return true;
}

/**
 * Tracks Tailwind's `md` breakpoint (768px) via matchMedia, using
 * useSyncExternalStore rather than a state+effect pair so the subscription
 * follows React's documented pattern for external browser APIs. Used to
 * pick between rendering a form inline (desktop) and behind a mobile
 * drawer, without ever mounting the same form twice (which would
 * duplicate input ids).
 */
export function useIsDesktop(): boolean {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}
