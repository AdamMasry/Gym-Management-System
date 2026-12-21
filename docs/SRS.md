# Software Requirements Specification: Nabd

Version 1.0, 2026-12-22. Team: Adam Elmasry, Belal, Hanin, Zeyad, Ahmed Ramadan.

## 1. Introduction

### 1.1 Purpose

This document says what the Nabd gym management system must do, who uses it and which limits it works under. It is the reference for the code, the tests and the project discussion.

### 1.2 Scope

Nabd is a web application that runs the daily work of one gym: accounts, memberships, payments, classes, training plans, progress tracking, check-in and emails. It does not run a shop, handle payroll or control door hardware.

### 1.3 Definitions

| Term | Meaning |
|---|---|
| Member | A gym customer with a Member account |
| Visitor | A person who is not logged in |
| Plan | A membership product the gym sells (name, days, price) |
| Membership | A member's period of access, from a start date to an end date |
| Freeze (pause) | A 1 to 30 day stop of a membership. The end date moves by the same number of days |
| Desk payment | A payment recorded by staff at the front desk |
| Instapay, E-Wallet | Money transfers the member makes outside the site and proves with a screenshot |
| Paymob | The online card payment provider (test mode) |
| Win-back email | An email sent to members who stopped coming |
| Streak | Number of gym days in a row under the streak rules in FR-35 |

### 1.4 References

- [README](../README.md), [Architecture](technical/architecture.md), [Configuration](technical/configuration.md), [Deployment and CI](technical/deployment-and-ci.md)
- [Diagrams](diagrams/README.md), [Testing](testing.md), [Milestones](milestones.md)
- GitHub issues: https://github.com/AdamMasry/Gym-Management-System/issues

## 2. Overall description

### 2.1 Product perspective

Nabd is a Django 6.1 web application with a PostgreSQL database. It is deployed on Railway with the database on Neon. It talks to two outside services: Paymob for card payments and Brevo for email. The component and deployment diagrams are in [diagrams/README.md](diagrams/README.md).

### 2.2 User classes

| User class | Description |
|---|---|
| Visitor | Can see the landing page, sign up and log in |
| Member | Buys and renews memberships, books classes, follows plans, tracks progress |
| Trainer | Keeps a profile, runs classes, writes workout plans and messages assigned members |
| Receptionist | Works at the front desk: check-in, desk payments, membership list |
| Admin | Manages users, plans, promo codes, exercises, payments and emails |

### 2.3 Operating environment

- Server: Python 3.13, Django 6.1, gunicorn, WhiteNoise, in a Docker image on Railway.
- Database: PostgreSQL 17 (Neon in production).
- Clients: any current browser on a phone or a computer.
- Time zone: Africa/Cairo.

### 2.4 Constraints

- Railway blocks outgoing SMTP, so email goes through the Brevo HTTPS API.
- Paymob runs in test mode only. No real money moves.
- Secrets live in environment variables and are never committed.
- Every change goes through a pull request with a green test run and one approval from another person.
- The interface is in English. Arabic and English is planned (issue #39).

### 2.5 Assumptions

- A member has one membership at a time.
- The gym works in one currency and one time zone.
- Staff check members in at the desk. There is no door hardware.

## 3. Functional requirements

Priority: **M** must have (built), **P** planned (open issue). The "Issue" column ties each requirement to the backlog, and the tests are listed in [testing.md](testing.md).

### 3.1 Accounts and roles

| ID | Requirement | Issue | Priority |
|---|---|---|---|
| FR-01 | A visitor can sign up with an email and a password. The password needs an uppercase letter, a number and a special character. | #4 | M |
| FR-02 | A user can log in and out. New accounts get the Member role. | #4 | M |
| FR-03 | Each role gets its own home page and menu. | #5, #38 | M |
| FR-04 | A page limited to some roles shows the login page to visitors and a 403 page to other roles. | #5 | M |
| FR-05 | A user can edit their name, phone and photo. | #6 | M |
| FR-06 | An admin can create users, change roles and deactivate accounts. | #6 | M |
| FR-07 | A receptionist role can open staff pages but not admin-only pages. | #40 | M |
| FR-08 | Trainers and admins keep a private to-do list. Members see a calendar of their gym days. | #47 | M |

### 3.2 Memberships

| ID | Requirement | Issue | Priority |
|---|---|---|---|
| FR-10 | An admin can create, edit and delete plans (name, days, price above zero, active flag). A plan with members cannot be deleted. | #7 | M |
| FR-11 | A member sees only active plans and can subscribe to one. | #8 | M |
| FR-12 | A member can renew a membership. | #8 | M |
| FR-13 | A member can freeze a membership for 1 to 30 days. The end date moves by the same number of days. | #8 | M |
| FR-14 | The membership status (Active, Frozen, Expired) is calculated from the dates. | #8 | M |
| FR-15 | A receptionist or admin sees the list of all memberships. | #8, #40 | M |
| FR-16 | A membership starts or is renewed only when its payment becomes Paid. | #10, #41 | M |

### 3.3 Payments, invoices and promo codes

| ID | Requirement | Issue | Priority |
|---|---|---|---|
| FR-20 | Every subscription or renewal creates a payment with the status Pending, Paid or Failed. Only one module changes this status. | #10, #41 | M |
| FR-21 | Staff can record a desk payment (cash, card or bank transfer) for a member. | #10, #40 | M |
| FR-22 | A member can pay by Instapay or E-Wallet: the site shows the number to pay and the member uploads a screenshot. | #41 | M |
| FR-23 | An admin can approve or reject each screenshot payment. A rejected payment is closed as Failed. | #41 | M |
| FR-24 | A member can pay online by card through Paymob. A signed webhook confirms the payment. The site checks the signature, amount, currency and integration before it marks a payment Paid. | #41 | M |
| FR-25 | Payments left open are closed: online after 1 hour, transfers without a screenshot after 24 hours. | #41 | M |
| FR-26 | Every payment has an invoice page. An invoice email with a PDF is sent after the payment is Paid. | #10, #45 | M |
| FR-27 | An admin can create promo codes (percent or fixed amount, expiry date, maximum uses). | #11 | M |
| FR-28 | A promo code can belong to one member and be used once. A failed payment gives the promo use back. | #46 | M |
| FR-29 | A member can renew with a promo code on a renew page. | #46 | M |

### 3.4 Check-in

| ID | Requirement | Issue | Priority |
|---|---|---|---|
| FR-30 | A member shows a QR code that works for 10 minutes. | #9 | M |
| FR-31 | Staff check a member in by scanning the code or typing the member's ID or email. The page says if the member may enter and why. | #9 | M |
| FR-32 | The front desk page shows unpaid members and a live list of today's check-ins and payments. | #40 | M |

### 3.5 Classes and training

| ID | Requirement | Issue | Priority |
|---|---|---|---|
| FR-40 | A trainer creates weekly classes with a day, time, length and capacity. | #13 | M |
| FR-41 | A member with an active membership books a class date. The site rejects past or started classes, double bookings, full classes and overlapping classes. | #14 | M |
| FR-42 | A member can cancel a booking up to 2 hours before the class. | #14 | M |
| FR-43 | A full class has a waitlist. When a spot opens, the next eligible member is booked. | #15 | M |
| FR-44 | An admin assigns one trainer to each member. | #16 | M |
| FR-45 | A trainer writes workout plans (exercises, sets, reps per day) for assigned members. | #17 | M |
| FR-46 | A member and their trainer can message each other. A member cannot message an unassigned trainer. | #43 | M |
| FR-47 | The exercise library can be searched and is managed by an admin. | #18 | M |
| FR-48 | A member logs weight and lifts and sees charts. | #18 | M |
| FR-49 | A trainer sees a member's latest targets and chart. | #51 | M |

### 3.6 Engagement and health

| ID | Requirement | Issue | Priority |
|---|---|---|---|
| FR-35 | A streak resets after 2 misses in a row or 3 misses in a week (the week starts on Saturday). Frozen days and today are not misses. | #47 | M |
| FR-36 | A member earns badges for visits and streaks (First Visit, On a Roll, One Week Strong, Regular, Two Weeks Strong, Committed, Unstoppable, Half Century, Century). | #44 | M |
| FR-37 | A member uses a calculator for BMI, BMR and daily calories, keeps a weight log and sets a target weight. | #51 | M |

### 3.7 Admin and communication

| ID | Requirement | Issue | Priority |
|---|---|---|---|
| FR-50 | The admin dashboard shows member counts, income and memberships about to expire. | #12 | M |
| FR-51 | Booking and membership emails are sent to members. | #45 | M |
| FR-52 | A motivational win-back email goes to members after 7 quiet days. A renewal email with a 10% member-only code goes 30 days after expiry. A member gets at most one code in 6 months and two in 12 months. | #45, #46 | M |
| FR-53 | An admin edits the win-back texts, sends win-back emails and reads a Send Log of every email with its result. | #45 | M |
| FR-54 | Light and dark themes, and pages that work on phones. | #38 | M |
| FR-60 | The interface is available in Arabic and English. | #39 | P |
| FR-61 | A gym shop sells products. | #42 | P |
| FR-62 | Members get class recommendations. | #48 | P |

## 4. External interfaces

### 4.1 User interface

Django templates with Bootstrap 5.3, Chart.js for charts, html5-qrcode to scan codes. Page lists are in the [README](../README.md#pages).

### 4.2 Paymob (payments)

- The site creates a payment intention with Paymob and sends the member to the Paymob checkout page.
- Paymob calls `POST /payments/online/webhook/`, signed with HMAC SHA-512. The member returns to `/payments/online/return/`.
- Test mode only. Keys come from the environment (`PAYMOB_*`).

### 4.3 Brevo (email)

- The site sends email through the Brevo HTTPS API with `BREVO_API_KEY`. The sender is `DEFAULT_FROM_EMAIL`.
- Every attempt is saved in the Send Log as Sent or Failed.

### 4.4 Database

PostgreSQL through psycopg 3. Production uses SSL (`DB_SSLMODE`).

## 5. Data requirements

The main data are users, trainer profiles, plans, memberships, pauses, payments, transfer screenshots, promo codes, check-ins, classes, bookings, waitlist entries, workout plans, exercises, weight and lift logs, messages, to-do items, health results and email records. The class diagram has every model with its fields and links: [diagrams/README.md](diagrams/README.md#class-diagram).

Transfer screenshots are stored in the database. Profile and exercise photos are stored as files, so on Railway they last only until the next deploy unless a permanent volume is added.

## 6. Non-functional requirements

| ID | Area | Requirement |
|---|---|---|
| NFR-01 | Security | Passwords are hashed by Django. Forms use CSRF protection (the Paymob webhook is the one exception and is checked by its HMAC signature). |
| NFR-02 | Security | The Django admin site is on a hidden URL set by `ADMIN_URL`. |
| NFR-03 | Security | Secrets are read from environment variables. `.env` is git-ignored. |
| NFR-04 | Security | Opening another person's data returns 404. Opening a page of another role returns 403. |
| NFR-05 | Reliability | Money and membership changes happen inside one database transaction. A failed email never breaks a payment. |
| NFR-06 | Reliability | The site refuses to start on a server when `SITE_URL` or the sender address would point to localhost. |
| NFR-07 | Maintainability | 538 automated tests run on every pull request. Migration drift fails the build. |
| NFR-08 | Portability | The app runs from one Dockerfile. Settings are environment variables. |
| NFR-09 | Usability | Pages work on phones. Light and dark themes. |
| NFR-10 | Performance | Static files are served by WhiteNoise. Pages are server-rendered. |
| NFR-11 | Process | `main` needs a green `test` check and one approval from someone who is not the author. |

## 7. Out of scope

Door hardware, payroll, a real payment account (Paymob is test only), native mobile apps, and the planned items FR-60 to FR-62.
