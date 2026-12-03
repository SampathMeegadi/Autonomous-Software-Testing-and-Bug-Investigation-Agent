/**
 * "Has this tab shown the landing page yet?"
 *
 * Uses sessionStorage, which belongs to one browser tab: every new tab or window
 * starts fresh (so the landing page opens first), while refreshes and in-app
 * navigation inside the same tab keep working without interruption.
 */
const KEY = "ata_landing_seen_session";

export function landingSeenThisTab(): boolean {
  try {
    return sessionStorage.getItem(KEY) === "1";
  } catch {
    return true; // storage blocked: never trap the user on the landing page
  }
}

export function markLandingSeen(): void {
  try {
    sessionStorage.setItem(KEY, "1");
  } catch {
    // convenience only
  }
}

/** Only allow in-app paths as a return target (no external redirects). */
export function safeNextPath(raw: string | null): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/home")) return "/";
  return raw;
}
