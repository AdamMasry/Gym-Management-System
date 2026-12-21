# Progress note: Promo codes: member-only and renew page (Issue #46)

**Date merged:** 2026-12-21
**Built by:** Zeyad (gczeyad)
**Merged by:** Adam Elmasry (AdamMasry)
**Issue:** #46 Promo codes: member-only and renew page
**PR:** #69

## Commits
- `Add emails, invoice PDF, win-back and member-only promo codes (#45, #46)` (Zeyad, 2026-12-21)

## What was built
- Promo codes can be tied to one member and used once.
- The renewal email gives a 10% member-only code, valid for 30 days. A member gets at most one such code in 6 months and two in 12 months.
- A renew page lets a member renew with a code.
- A bug where subscribing through Paymob failed was fixed in the same PR.

## Next
Final documentation.
