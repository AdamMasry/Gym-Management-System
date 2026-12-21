# Milestones

Milestones group the backlog issues into delivery stages. The same milestones exist on GitHub (Issues, then Milestones), and each issue is attached to one. Dates are the planned end of each stage. All issue links are in the [issue list](https://github.com/AdamMasry/Gym-Management-System/issues).

| # | Milestone | Dates | Issues | Status |
|---|---|---|---|---|
| 1 | Foundation | 2026-11-06 to 2026-11-12 | #1 skeleton, #3 board and labels, #4 registration and login, #5 roles and permissions, #6 profile and user management, #7 membership plans, #16 trainer profiles | Done |
| 2 | Memberships, payments and classes | 2026-11-13 to 2026-11-29 | #8 subscribe, renew, freeze, #10 payments and invoices, #11 promo codes, #13 class schedule, #17 workout plans | Done |
| 3 | Booking and deployment | 2026-11-30 to 2026-12-06 | #2 CI, #14 booking, #37 PostgreSQL and deployment, #38 home page and layout, #9 check-in | Done |
| 4 | Extended features | 2026-12-07 to 2026-12-17 | #12 admin dashboard, #15 waitlist, #18 progress tracking, #43 messaging | Done |
| 5 | Final features and live site | 2026-12-18 to 2026-12-22 | #40 receptionist, #41 online payments, #44 badges, #45 emails, #46 member-only promo codes, #47 calendar, streaks, to-do, #51 health calculators | Done |
| 6 | Future backlog | not scheduled | #39 Arabic and English, #42 gym shop, #48 class recommendations | Open |

## Create the milestones on GitHub

Option A, in the browser: repository, Issues, Milestones, New milestone. Create the six above (title, due date), then open each issue and choose its milestone on the right side.

Option B, with the GitHub CLI (`gh auth login` first). Save the script below as `milestones.ps1` and run it in PowerShell from any folder. It changes only milestones and issue labels on GitHub. It does not touch git or your files.

```powershell
$repo = "AdamMasry/Gym-Management-System"
$plan = @(
  @{ title = "1 Foundation"; due = "2026-11-12"; issues = 1,3,4,5,6,7,16 },
  @{ title = "2 Memberships, payments and classes"; due = "2026-11-29"; issues = 8,10,11,13,17 },
  @{ title = "3 Booking and deployment"; due = "2026-12-06"; issues = 2,14,37,38,9 },
  @{ title = "4 Extended features"; due = "2026-12-17"; issues = 12,15,18,43 },
  @{ title = "5 Final features and live site"; due = "2026-12-22"; issues = 40,41,44,45,46,47,51 },
  @{ title = "6 Future backlog"; due = $null; issues = 39,42,48 }
)
foreach ($m in $plan) {
  $args = @("api", "repos/$repo/milestones", "-f", "title=$($m.title)")
  if ($m.due) { $args += @("-f", "due_on=$($m.due)T23:59:59Z") }
  $created = gh @args | ConvertFrom-Json
  foreach ($n in $m.issues) {
    gh api -X PATCH "repos/$repo/issues/$n" -F milestone=$($created.number) | Out-Null
  }
  Write-Host "Created $($m.title) with $($m.issues.Count) issues"
}
```

Closed milestones: after the script runs, open each finished milestone on GitHub and press "Close milestone" (milestones 1 to 5). Milestone 6 stays open.

## Scrum meeting notes

The team's progress notes are in [scrum-notes/](scrum-notes/). Each merged issue has one note, and [scrum-notes/README.md](scrum-notes/README.md) lists them by sprint.
