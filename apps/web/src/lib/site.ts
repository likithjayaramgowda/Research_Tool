/** Where people report problems: the public repository's issue tracker (always available). */
export const ISSUES_URL = "https://github.com/likithjayaramgowda/Research_Tool/issues";

/**
 * The support email shown on the privacy page, or null when it is not set or not an address.
 *
 * It comes from NEXT_PUBLIC_SUPPORT_EMAIL, which is public by nature (it is printed on a page).
 * The check is deliberately plain: one "@", something either side, no spaces or angle brackets,
 * so a typo in the setting cannot put a broken or odd-looking link on the page.
 */
export function supportEmail(raw: string | undefined): string | null {
  const value = raw?.trim() ?? "";
  return /^[^\s@<>"']+@[^\s@<>"']+\.[^\s@<>"']+$/.test(value) ? value : null;
}
