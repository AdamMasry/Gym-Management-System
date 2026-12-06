# Progress note: Promo codes (Issue #11)

**Date merged:** 2026-11-29
**Built by:** Belal
**Merged by:** Adam Elmasry (AdamMasry)
**Issue:** #11 Promo codes
**PR:** #35

## Commits
- `Implement promo codes feature` (Belal, 2026-11-29)

## What was built
- Admins create and edit promo codes, with a percentage or a fixed discount, an expiry date, and a maximum number of uses.
- Admins can turn a code off without deleting it.
- The promo code list shows each code's status: Active, Inactive, Expired, or Usage Limit Reached.
- A code that is inactive, expired, or fully used is rejected.
- A discount can never make the price negative.
- Each payment now stores the promo code used and the discount amount. Both show on the payment history and on the invoice.

## Next
Member-only promo codes and promo codes on the renew page (Issue #46), later.
