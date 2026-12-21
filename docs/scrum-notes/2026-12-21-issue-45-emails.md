# Progress note: Emails: notifications, invoice PDF and win-back (Issue #45)

**Date merged:** 2026-12-21
**Built by:** Zeyad (gczeyad)
**Merged by:** Adam Elmasry (AdamMasry)
**Issue:** #45 Emails: notifications, invoice PDF and win-back
**PR:** #69

## Commits
- `Add emails, invoice PDF, win-back and member-only promo codes (#45, #46)` (Zeyad, 2026-12-21)

## What was built
- New `notifications` app sends booking, membership and invoice emails.
- The invoice email carries a PDF invoice after the payment is saved.
- Win-back emails: a motivational email after 7 quiet days, and a renewal email 30 days after a membership expires.
- Emails go out through the Brevo HTTPS API, because Railway blocks SMTP.
- Admin pages: Win-back, Messages (edit the texts) and a Send Log that shows every email and whether it was sent or failed.
- The site refuses to start on a server with a localhost sender or site URL, so broken email settings are caught at startup.

## Next
Seed demo data for the live site and final documentation.
