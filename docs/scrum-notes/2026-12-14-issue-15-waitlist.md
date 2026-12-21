# Progress note: Waitlist (Issue #15)

**Date merged:** 2026-12-14
**Built by:** Ahmed Ramadan
**Merged by:** Adam Elmasry (AdamMasry)
**Issue:** #15 Waitlist
**PR:** #59

## Commits
- `Add class waitlist with automatic promotion on cancel (#15)` (Ahmed Ramadan, 2026-12-14)
- `test: add tests for waitlist, class schedule and booking (#15, #13, #14)` (Ahmed Ramadan, 2026-12-14)
- `Fix: put Booking Meta back inside the Booking model` (Adam, 2026-12-14)

## What was built
- When a class is full, a member can join the waitlist and leave it again.
- When someone cancels a booking, the first person on the waitlist gets the spot automatically.
- Tests were added for the waitlist, the class schedule and booking.
- Adam fixed a small mistake in the Booking model (its Meta class had slipped outside the model) before merging.

## Next
Messaging (Issue #43) and the trainer features.
