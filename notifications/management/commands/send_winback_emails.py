from django.core.management.base import BaseCommand

from notifications import winback


class Command(BaseCommand):
    help = "Send the win-back emails that are due today. Run it once a day."

    def handle(self, *args, **options):
        sent = winback.run()
        self.stdout.write(f"Sent {sent} win-back email{'s' if sent != 1 else ''}.")