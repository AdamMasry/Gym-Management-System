# Progress note: Online payment sandbox (Instapay, E-Wallet, Paymob) (Issue #41)

**Date merged:** 2026-12-21
**Built by:** Belal (Belal20006)
**Merged by:** Adam Elmasry (AdamMasry)
**Issue:** #41 Online payment sandbox (Instapay, E-Wallet, Paymob)
**PR:** #68

## Commits
- `Add Instapay, E-Wallet and Paymob payments (#41)` (Belal, 2026-12-20)

## What was built
- Members can pay by Instapay or E-Wallet: they see the number to pay, then upload a screenshot of the transfer.
- An admin reviews the screenshots on a Pending Payments page and approves or rejects each one.
- Members can pay online by card through Paymob (test mode). A signed webhook (HMAC SHA-512) confirms the payment.
- Payments that are never finished are closed after a while: online after 1 hour, transfers without a screenshot after 24 hours.
- Webhook, return page, upload, approval and expiry rules all have tests.

## Next
Emails and invoices (Issue #45) and member-only promo codes (Issue #46).
