# Progress note: Booking and cancellation (Issue #14)

**Date merged:** 2026-12-01
**Built by:** Ahmed Ramadan
**Merged by:** Adam Elmasry (AdamMasry)
**Issue:** #14 Booking and cancellation
**PR:** #36

## Commits
- `feat: add class booking for members` (Ahmed Ramadan, 2026-11-30)

## What was built
- Members book a class for a date that matches the class day.
- Booking is rejected when:
  - the date is in the past, or the class has already started
  - the member has no active membership
  - the member already booked this class
  - the class is full
  - the class overlaps another booking
- Members see their bookings on a My Bookings page.
- Members cancel a booking up to 2 hours before the class. After that, cancelling is rejected.
- A cancelled spot goes back to the class, and the member can book it again.

## Next
Waitlist (Issue #15), which depends on this work.
