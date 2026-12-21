# Diagrams

Every diagram exists in two forms:

- **draw.io files** in [drawio/](drawio/). Open them at https://app.diagrams.net (File, Open from, Device) or in the draw.io desktop app, and edit them there. Each file has several pages, shown as tabs at the bottom.
- **PNG pictures** in [png/](png/), exported from the same files, shown below.
- **Mermaid versions** in this folder (`*.md`). GitHub draws them right on the page.

| Diagram | draw.io file | Mermaid version |
|---|---|---|
| Use case | [use-case-diagram.drawio](drawio/use-case-diagram.drawio) | [use-case-diagram.md](use-case-diagram.md) |
| Class | [class-diagram.drawio](drawio/class-diagram.drawio) | [class-diagram.md](class-diagram.md) |
| Sequence (payments) | [payment-sequence.drawio](drawio/payment-sequence.drawio) | [payment-sequence.md](payment-sequence.md) |
| State (membership) | [membership-states.drawio](drawio/membership-states.drawio) | [membership-states.md](membership-states.md) |
| Architecture (components and deployment) | [architecture.drawio](drawio/architecture.drawio) | [../technical/architecture.md](../technical/architecture.md) |

## Use case diagram

Three pages: visitor and member, trainer and receptionist, admin. Paymob and Brevo appear as outside systems.

![Use cases: visitor and member](png/use-case-diagram-1-visitor-and-member.png)

![Use cases: trainer and receptionist](png/use-case-diagram-2-trainer-and-receptionist.png)

![Use cases: admin](png/use-case-diagram-3-admin.png)

## Class diagram

Five pages, one per area. Boxes are models, lines are links, and the numbers are how many of each side.

![Classes: accounts and trainers](png/class-diagram-1-accounts-and-trainers.png)

![Classes: progress logs and exercises](png/class-diagram-2-progress-logs-and-exercises.png)

![Classes: classes and bookings](png/class-diagram-3-classes-and-bookings.png)

![Classes: memberships and payments](png/class-diagram-4-memberships-and-payments.png)

![Classes: health and emails](png/class-diagram-5-health-and-emails.png)

## Sequence diagrams

How a payment moves through the system for each method. Only `memberships/payments.py` changes a payment status.

![Pay at the gym](png/payment-sequence-1-1-pay-at-the-gym.png)

![Instapay or E-Wallet](png/payment-sequence-2-2-instapay-or-e-wallet.png)

![Online card with Paymob](png/payment-sequence-3-3-online-card-paymob.png)

## State diagram

![Membership states](png/membership-states-1-membership-states.png)

## Architecture

![Components](png/architecture-1-1-components.png)

![Deployment](png/architecture-2-2-deployment.png)
