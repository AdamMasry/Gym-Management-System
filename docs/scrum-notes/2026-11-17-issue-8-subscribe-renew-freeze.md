# Progress note: Subscribe, renew, and freeze (Issue #8)

**Date merged:** 2026-11-17
**Built by:** Zeyad
**Merged by:** Adam Elmasry (AdamMasry)
**Issue:** #8 Subscribe, renew, and freeze
**PR:** #29, with a follow-up fix in #30

## Commits
- `feat: add subscriptions, renew, freeze` (zeyad, 2026-11-17)
- `fix: add freeze form to membership page` (zeyad, 2026-11-17)

## What was built
- Members subscribe to a plan. The end date is the start date plus the plan's days.
- Members renew a membership, which extends the end date.
- Members freeze a membership for a number of days. A frozen membership cannot be frozen again, and cannot be renewed twice in a row.
- Every membership shows a status: Active, Frozen, or Expired.
- Admins see a list of all memberships.
- The follow-up fix added the missing freeze form page.

## Next
Payment recording and invoices (Issue #10) and class booking (Issue #14), which needs an active membership.
