# Progress note: PostgreSQL and deployment setup (Issue #37)

**Date merged:** 2026-12-03
**Built by:** Adam Elmasry (AdamMasry)
**Merged by:** Zeyad Hatem
**Issue:** #37 PostgreSQL and deployment setup
**PR:** #49

## Commits
- `feat: switch to PostgreSQL and read settings from .env` (AdamMasry, 2026-12-03)

## What was built
- The project now uses PostgreSQL instead of SQLite.
- Database settings and secrets are read from a `.env` file, which is ignored by git.
- The README explains how to set up the database and the `.env` file.

## Next
A hosting decision, then deployment.
