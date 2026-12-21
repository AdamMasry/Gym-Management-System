# Progress note: Calendar, streaks and to-do lists (Issue #47)

**Date merged:** 2026-12-20
**Built by:** Ahmed Ramadan
**Merged by:** Adam Elmasry (AdamMasry)
**Issue:** #47 Calendar, streaks and to-do lists
**PR:** #66

## Commits
- `Add streaks, pauses, calendars and to-do lists (#47)` (Ahmed Ramadan, 2026-12-20)

## What was built
- Members see a calendar of their gym days.
- The streak resets after 2 misses in a row or 3 misses in a week (a week starts on Saturday). Frozen days and today are never counted as misses.
- Freezing a membership creates a pause record, and the streak skips those days.
- Every user has a private to-do list.
- Streak, pause and to-do rules have tests.

## Next
Achievement badges build on the streak and check-in data.
