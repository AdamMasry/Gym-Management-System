# Use case diagram

Actors are the boxes on the left. Each rounded shape is something the actor can do.
Mermaid has no UML use case type, so these are drawn as flowcharts. GitHub draws them by itself.
Paymob and Brevo are outside services that the site calls.

## Visitor and member

```mermaid
flowchart LR
    V[Visitor]
    M[Member]
    P[Paymob]

    subgraph Account
        UC1([Sign up])
        UC2([Log in])
        UC3([Edit profile and photo])
    end
    subgraph Membership
        UC4([Subscribe to a plan])
        UC5([Renew membership])
        UC6([Freeze membership, 1 to 30 days])
        UC7([Use a promo code])
        UC8([See my QR code for check-in])
        UC9([See calendar, streak and badges])
    end
    subgraph Payments
        UC10([Pay at the gym])
        UC11([Pay by Instapay or E-Wallet and upload a screenshot])
        UC12([Pay online by card])
        UC13([See payments and invoices])
    end
    subgraph Classes
        UC14([See the class schedule])
        UC15([Book or cancel a class])
        UC16([Join or leave the waitlist])
    end
    subgraph Training and health
        UC17([Follow my workout plan])
        UC18([Message my trainer])
        UC19([Log weight and lifts and see charts])
        UC20([Use the health calculator])
        UC21([Keep a weight log and target])
    end

    V --> UC1
    V --> UC2
    M --> UC2
    M --> UC3
    M --> UC4
    M --> UC5
    M --> UC6
    M --> UC8
    M --> UC9
    M --> UC13
    M --> UC14
    M --> UC15
    M --> UC16
    M --> UC17
    M --> UC18
    M --> UC19
    M --> UC20
    M --> UC21
    UC4 -.->|may include| UC7
    UC5 -.->|may include| UC7
    UC4 -.->|choose one| UC10
    UC4 -.->|choose one| UC11
    UC4 -.->|choose one| UC12
    UC12 --- P
    UC15 -.->|when full| UC16
```

## Trainer, receptionist and admin

```mermaid
flowchart LR
    T[Trainer]
    R[Receptionist]
    A[Admin]
    B[Brevo email]

    subgraph Trainer work
        T1([Keep my trainer profile])
        T2([Add and edit my weekly classes])
        T3([Write and edit workout plans])
        T4([Message my assigned members])
        T5([See health results of assigned members])
        T6([Keep a private to-do list])
    end
    subgraph Front desk
        R1([Check a member in by QR, ID or email])
        R2([Record a payment at the desk])
        R3([See all memberships])
        R4([See the Front Desk feed])
        R5([View plans, read only])
    end
    subgraph Admin work
        A1([Manage users and roles])
        A2([Manage plans])
        A3([Create promo codes, also member-only])
        A4([Assign a trainer to a member])
        A5([Approve or reject Instapay and E-Wallet payments])
        A6([Manage the exercise library])
        A7([See the admin dashboard])
        A8([Edit win-back messages])
        A9([Send win-back emails])
        A10([Read the Send Log])
    end

    T --> T1
    T --> T2
    T --> T3
    T --> T4
    T --> T5
    T --> T6
    R --> R1
    R --> R2
    R --> R3
    R --> R4
    R --> R5
    A --> R1
    A --> R2
    A --> R3
    A --> A1
    A --> A2
    A --> A3
    A --> A4
    A --> A5
    A --> A6
    A --> A7
    A --> A8
    A --> A9
    A --> A10
    A --> T6
    A5 -.->|invoice email| B
    A9 -.->|win-back email| B
    R2 -.->|invoice email| B
```
