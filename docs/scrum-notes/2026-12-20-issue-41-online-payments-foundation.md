# Progress note: Online payment sandbox (foundation, part 1) (Issue #41)

**Date merged:** 2026-12-20
**Built by:** Belal (Belal20006)
**Merged by:** Adam Elmasry (AdamMasry)
**Issue:** #41 Online payment sandbox (foundation, part 1)
**PR:** #65

## Commits
- `Add payment status and mark paid function (#41)` (Belal, 2026-12-20)
- `Fix desk promo rule and add missing payment tests (#41)` (Belal, 2026-12-20)

## What was built
- A payment now has a status: Pending, Paid or Failed.
- One module, `memberships/payments.py`, is the only place that changes a payment status. A membership starts only when a payment becomes Paid.
- A fix made desk payments follow the same promo code rule as online payments.
- More payment tests were added.

## Next
Instapay, E-Wallet and Paymob payments (part 2 of Issue #41).
