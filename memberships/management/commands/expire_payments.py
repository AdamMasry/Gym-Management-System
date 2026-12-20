from django.core.management.base import BaseCommand

from memberships.payments import expire_abandoned


class Command(BaseCommand):
    help = "Expire abandoned membership payments."

    def handle(self, *args, **options):
        count = expire_abandoned()
        self.stdout.write(str(count))
