from django.db.models.signals import post_save
from django.dispatch import receiver

from memberships.models import CheckIn

from .badges import award_badges


@receiver(post_save, sender=CheckIn)
def check_badges_after_check_in(sender, instance, created, **kwargs):
    if created:
        award_badges(instance.member)
