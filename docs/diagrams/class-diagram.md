# Class diagram

The classes are the Django models. Each box lists the main fields. Lines show how the tables are linked.
The diagram is split by app so that it stays readable. GitHub draws the Mermaid blocks below by itself.

## Accounts, training and classes

```mermaid
classDiagram
    direction LR

    class User {
        +email
        +phone
        +photo
        +role
    }
    class TodoItem {
        +title
        +date
        +is_done
    }
    class TrainerProfile {
        +specialty
        +bio
    }
    class TrainerAssignment {
        +assigned_at
    }
    class GymClass {
        +name
        +day
        +class_time
        +duration_minutes
        +capacity
    }
    class Booking {
        +class_date
        +status
        +booked_at
        +cancelled_at
        +from_waitlist
    }
    class WaitlistEntry {
        +class_date
        +joined_at
    }
    class WorkoutPlan {
        +title
        +notes
    }
    class PlanExercise {
        +name
        +day
        +sets
        +reps
    }
    class Exercise {
        +name
        +muscle_group
        +equipment
        +level
        +is_visible
    }
    class ExerciseImage {
        +static_path
        +upload
        +order
    }
    class WeightLog {
        +weight_kg
        +date
    }
    class LiftLog {
        +exercise
        +weight_kg
        +date
    }
    class Message {
        +body
        +sent_at
        +read_at
    }
    class Badge {
        +code
        +earned_at
    }

    User "1" --> "0..*" TodoItem : owns
    User "1" --> "0..1" TrainerProfile : trainer has
    User "1" --> "0..1" TrainerAssignment : member has one trainer
    User "1" --> "0..*" TrainerAssignment : trainer looks after
    User "1" --> "0..*" GymClass : trainer runs
    User "1" --> "0..*" Booking : member books
    GymClass "1" --> "0..*" Booking
    User "1" --> "0..*" WaitlistEntry : member waits
    GymClass "1" --> "0..*" WaitlistEntry
    User "1" --> "0..*" WorkoutPlan : member follows
    User "1" --> "0..*" WorkoutPlan : trainer writes
    WorkoutPlan "1" *-- "1..*" PlanExercise
    Exercise "1" *-- "0..*" ExerciseImage
    User "1" --> "0..*" WeightLog : logs
    User "1" --> "0..*" LiftLog : logs
    Exercise "0..1" <-- "0..*" LiftLog : picked from
    User "1" --> "0..*" Message : sends and receives
    User "1" --> "0..*" Badge : earns
```

## Memberships, payments and check-in

```mermaid
classDiagram
    direction LR

    class User {
        +email
        +role
    }
    class MembershipPlan {
        +name
        +duration_days
        +price
        +is_active
    }
    class Membership {
        +start_date
        +end_date
        +frozen_until
        +last_action
        +status()
        +subscribe()
        +renew()
        +freeze(days)
    }
    class MembershipPause {
        +start_date
        +end_date
    }
    class PromoCode {
        +code
        +discount_type
        +discount_value
        +expiry_date
        +max_uses
        +used_count
        +is_active
        +source
    }
    class Payment {
        +amount
        +discount_amount
        +payment_method
        +invoice_number
        +payment_date
        +status
        +provider_reference
        +review_note
    }
    class TransferScreenshot {
        +image
        +content_type
        +uploaded_at
    }
    class CheckIn {
        +checked_at
    }

    User "1" --> "0..1" Membership : member has
    MembershipPlan "1" --> "0..*" Membership
    Membership "1" *-- "0..*" MembershipPause : freezes and gaps
    User "1" --> "0..*" Payment : pays
    MembershipPlan "1" --> "0..*" Payment
    Membership "0..1" <-- "0..*" Payment
    PromoCode "0..1" <-- "0..*" Payment : discount
    User "0..1" <-- "0..*" PromoCode : member-only code
    Payment "1" *-- "0..1" TransferScreenshot : Instapay and E-Wallet
    User "1" --> "0..*" CheckIn : member
    User "0..1" <-- "0..*" CheckIn : recorded by staff
```

## Health and emails

```mermaid
classDiagram
    direction LR

    class User {
        +email
        +role
    }
    class HealthResult {
        +sex
        +age
        +height_cm
        +weight_kg
        +activity
        +goal
        +bmi
        +bmr
        +maintenance
        +target
        +protein_g
        +water_l
    }
    class WeightEntry {
        +weight_kg
        +date
    }
    class TargetWeight {
        +target_kg
    }
    class EmailLog {
        +to_email
        +kind
        +subject
        +attachment
        +status
        +error
        +sent_at
    }
    class WinbackMessage {
        +kind
        +subject
        +body
        +is_active
        +order
    }
    class PromoCode {
        +code
        +source
    }

    User "1" --> "0..*" HealthResult : calculates
    User "1" --> "0..*" WeightEntry : logs
    User "1" --> "0..1" TargetWeight : sets
    User "1" --> "0..*" EmailLog : receives
    WinbackMessage "0..1" <-- "0..*" EmailLog : text used
    PromoCode "0..1" <-- "0..*" EmailLog : code sent
```
