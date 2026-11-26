/**
 * The message for an `?error=` code on the sign-in page, or null for none.
 *
 * Unknown codes get the generic message rather than being echoed back, so a crafted link cannot
 * put its own words on the page.
 */
export function signInErrorMessage(code: string | null): string | null {
  switch (code) {
    case null:
    case "":
      return null;
    case "identity_already_exists":
      return "TODO(copy): That Google account already has a LitLens library. Continue with Google again to open it; the demo session ends.";
    case "captcha":
      return "TODO(copy): We could not check that you are a person. Wait for the check to finish, or reload the page and try again.";
    default:
      return "TODO(copy): Sign-in did not finish. Please try again.";
  }
}
