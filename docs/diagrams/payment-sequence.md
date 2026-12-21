# Payment sequence diagrams

There is one rule behind all three flows: only `memberships/payments.py` changes a payment's status.
A payment is `PENDING`, `PAID` or `FAILED`. When it becomes `PAID`, the membership starts or is renewed,
and the invoice email with the PDF is sent after the database commit.

## 1. Pay at the gym (cash, card or bank transfer)

```mermaid
sequenceDiagram
    actor Staff as Receptionist or Admin
    participant Site as Nabd site
    participant Pay as payments.py
    participant DB as PostgreSQL
    participant Mail as Brevo

    Staff->>Site: Record payment for a member (plan, method, promo code)
    Site->>Pay: start_payment()
    Pay->>DB: close this member's old open payments
    Pay->>DB: create Payment (PENDING), use promo code
    Pay->>Pay: gym method, so mark_paid() right away
    Pay->>DB: start or renew the Membership, Payment = PAID
    Pay-->>Mail: after commit, send invoice with PDF
    Mail-->>Pay: accepted or failed (written to Send Log)
    Site-->>Staff: Payment recorded
```

## 2. Instapay or E-Wallet (screenshot, then approval)

```mermaid
sequenceDiagram
    actor Member
    participant Site as Nabd site
    participant Pay as payments.py
    participant DB as PostgreSQL
    actor Admin
    participant Mail as Brevo

    Member->>Site: Subscribe or renew, pick Instapay or E-Wallet
    Site->>Pay: start_payment()
    Pay->>DB: create Payment (PENDING)
    Site-->>Member: Show the number to pay and an upload box
    Member->>Site: Upload the transfer screenshot
    Site->>DB: save TransferScreenshot (payment now waits for approval)
    Admin->>Site: Open Pending Payments
    Site-->>Admin: List with screenshots
    alt Admin approves
        Admin->>Site: Approve
        Site->>Pay: decide(approve)
        Pay->>DB: start or renew Membership, Payment = PAID
        Pay-->>Mail: after commit, send invoice with PDF
    else Admin rejects
        Admin->>Site: Reject
        Site->>Pay: decide(reject)
        Pay->>DB: Payment = FAILED, give the promo use back
    end
    Note over Pay,DB: A payment with no screenshot for 24 hours is closed as FAILED
```

## 3. Online card payment (Paymob)

```mermaid
sequenceDiagram
    actor Member
    participant Site as Nabd site
    participant Pay as payments.py
    participant DB as PostgreSQL
    participant Paymob
    participant Mail as Brevo

    Member->>Site: Subscribe or renew, pick Card (Paymob)
    Site->>Pay: start_payment()
    Pay->>DB: create Payment (PENDING)
    Site->>Paymob: Create intention (amount, webhook URL, return URL)
    Paymob-->>Site: client secret
    Site-->>Member: Redirect to the Paymob checkout page
    Member->>Paymob: Enter card details
    Paymob->>Site: POST /payments/online/webhook/ (signed with HMAC)
    Site->>Site: Check the HMAC, amount, currency and integration
    alt Signature and details are right and payment succeeded
        Site->>Pay: mark_paid()
        Pay->>DB: start or renew Membership, Payment = PAID
        Pay-->>Mail: after commit, send invoice with PDF
    else Payment failed
        Site->>Pay: mark_failed()
        Pay->>DB: Payment = FAILED
    else Something does not match
        Site->>Pay: hold_for_admin()
        Pay->>DB: Payment stays PENDING with a note for the admin
    end
    Paymob-->>Member: Redirect to /payments/online/return/
    Site-->>Member: My Membership page with the result
    Note over Pay,DB: An online payment still open after 1 hour is closed as FAILED
```
