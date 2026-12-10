#!/usr/bin/env bash
# The browser tests CI runs: the `auth-` specs plus every test tagged @ci.
#
# It first counts the tests the selection picks and fails if that is below FLOOR. A test that
# loses its @ci tag, or a spec renamed out of the pattern, would otherwise drop out of CI
# without any failure (which is how the demo-loop tests ended up local-only once). The number
# is a floor, not an exact count: adding tests is fine. When you add tests, raise FLOOR to the
# new total ("Total: N" from `pnpm exec playwright test --list --grep "@ci|auth-"`).
#
# The count includes Playwright's two session-setup tests.
set -euo pipefail

GREP='@ci|auth-'
FLOOR=107

listing=$(pnpm exec playwright test --list --grep "$GREP")
total=$(sed -n 's/^Total: \([0-9][0-9]*\) test.*/\1/p' <<<"$listing")
if [ -z "$total" ]; then
  echo "FAIL: could not read the test count from 'playwright test --list'" >&2
  exit 1
fi
if [ "$total" -lt "$FLOOR" ]; then
  echo "FAIL: the CI selection picks $total tests, below the floor of $FLOOR." >&2
  echo "A test lost its @ci tag or was renamed out of the 'auth-' pattern. If tests were removed on" >&2
  echo "purpose, lower FLOOR in apps/web/scripts/e2e-ci.sh and say why in the commit." >&2
  exit 1
fi
echo "ok: the CI selection picks $total tests (floor $FLOOR)"

exec pnpm exec playwright test --grep "$GREP" "$@"
