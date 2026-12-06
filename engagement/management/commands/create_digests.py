from django.core.management.base import BaseCommand
from engagement.services import saved_search_digests


class Command(BaseCommand):
    help = 'Queue daily saved-search digests. Schedule once each morning in Europe/Sofia.'
    def handle(self, *args, **options):
        saved_search_digests()
        self.stdout.write(self.style.SUCCESS('Saved-search digests queued.'))
