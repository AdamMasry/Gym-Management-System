from django.db import migrations

MESSAGES = [
    ("MOTIVATIONAL", "Your bench is free tonight",
     "Hi {first_name},\n\nIt has been {days_quiet} days since your last check-in. The evening floor is quiet after 9 PM, and your workout plan is where you left it."),
    ("MOTIVATIONAL", "A short session still counts",
     "Hi {first_name},\n\nTwenty minutes on the bike is enough to get going again. We are open every day from 6:00 AM to 12:00 AM."),
    ("MOTIVATIONAL", "This week's classes have room for you",
     "Hi {first_name},\n\nIt has been {days_quiet} days. Pick one class this week and let the trainer do the planning."),
    ("MOTIVATIONAL", "Your plan is waiting where you left it",
     "Hi {first_name},\n\nYour trainer kept your workout plan as it was. Come in, open My Workout and start with day one."),
    ("MOTIVATIONAL", "We miss the sound of your plates",
     "Hi {first_name},\n\nThe gym is not the same without you. Come in any day from 6:00 AM to midnight."),
    ("RENEWAL", "Come back to Nabd with 10% off",
     "Hi {first_name},\n\nYour {plan} membership ended on {ended_on}. Your spot on the floor is still here.\n\nUse {code} before {code_expires} for 10% off any plan. The code works once and only for you."),
    ("RENEWAL", "Your spot at Nabd, 10% lighter",
     "Hi {first_name},\n\nHere is {code}: 10% off your next plan, one use, until {code_expires}."),
    ("RENEWAL", "Start again this week",
     "Hi {first_name},\n\nIt has been a month since your {plan} ended. {code} takes 10% off any plan until {code_expires}."),
]


def add_messages(apps, schema_editor):
    WinbackMessage = apps.get_model("notifications", "WinbackMessage")
    for order, (kind, subject, body) in enumerate(MESSAGES, start=1):
        WinbackMessage.objects.get_or_create(
            subject=subject,
            defaults={"kind": kind, "body": body, "order": order},
        )


def remove_messages(apps, schema_editor):
    WinbackMessage = apps.get_model("notifications", "WinbackMessage")
    WinbackMessage.objects.filter(subject__in=[subject for _, subject, _ in MESSAGES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(add_messages, remove_messages),
    ]