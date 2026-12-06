from datetime import timedelta
from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone
from engagement.models import Favorite, RecentView


class Command(BaseCommand):
    help = 'Remove expired closed-listing favorites and recent browsing entries.'
    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(days=settings.FAVORITE_CLOSED_RETENTION_DAYS)
        Favorite.objects.filter(listing__availability='found_home', listing__closed_at__lt=cutoff).delete()
        RecentView.objects.filter(viewed_at__lt=timezone.now() - timedelta(days=30)).delete()
        self.stdout.write(self.style.SUCCESS('Expired history removed.'))
