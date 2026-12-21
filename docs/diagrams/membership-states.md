# Membership states

A membership is Active, Frozen or Expired. The state is worked out from the dates, so it is never stored.

```mermaid
stateDiagram-v2
    [*] --> Active : Subscribe and pay
    Active --> Frozen : Freeze for 1 to 30 days
    Frozen --> Active : Freeze period ends
    Active --> Active : Renew (end date moves by the plan length)
    Frozen --> Frozen : Renew once (waits until the freeze ends)
    Active --> Expired : End date passes
    Frozen --> Expired : End date passes
    Expired --> Active : Renew and pay (new start date)
    Expired --> [*]
```

Rules from the code:
- Freezing adds the same number of days to the end date and records a pause, so the streak does not break.
- An expired membership cannot be frozen. It must be renewed first.
- A frozen membership that was already renewed cannot be renewed again until the freeze ends.
- When an expired member renews, the gap between the old end date and today is recorded as a pause.
