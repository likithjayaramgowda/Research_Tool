/**
 * Placeholder wording (docs/design.md). Every string wrapped in `draft()` is the owner's to
 * rewrite; `grep -rn "draft(" src` lists them all.
 *
 * It returns the text unchanged, so visitors never see a marker. The old convention put
 * "TODO(copy): " into the visible text itself, which showed on public pages a recruiter sees.
 */
export function draft(text: string): string {
  return text;
}
