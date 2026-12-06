from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from engagement.models import EmailDelivery, SavedSearch


class Command(BaseCommand):
    help = 'Send queued notification emails; retry failures up to five times.'
    def handle(self, *args, **options):
        ids = list(EmailDelivery.objects.filter(sent_at__isnull=True, attempts__lt=5).values_list('pk', flat=True)[:100])
        for pk in ids:
            with transaction.atomic():
                delivery = EmailDelivery.objects.select_for_update().select_related('notification__user').get(pk=pk)
                if delivery.sent_at or delivery.attempts >= 5:
                    continue
                notification = delivery.notification
                user = notification.user
                opted_in = {'message': user.notify_messages, 'price_drop': user.notify_price_drops, 'saved_search': user.notify_searches}.get(notification.kind, False)
                if notification.kind == 'saved_search':
                    search_id = notification.key.split(':')[1]
                    opted_in = opted_in and SavedSearch.objects.filter(pk=search_id, user=user, alerts_enabled=True).exists()
                delivery.attempts += 1
                if not opted_in or not user.is_active or not user.email_verified:
                    delivery.last_error = 'Suppressed by current account preferences.'
                    delivery.attempts = 5
                else:
                    try:
                        send_mail('GavMarket notification', notification.message + '\n' + settings.FRONTEND_URL, settings.DEFAULT_FROM_EMAIL, [user.email])
                    except Exception as exc:
                        # Do not log SMTP credentials, recipients or provider response text.
                        delivery.last_error = type(exc).__name__
                    else:
                        delivery.sent_at = timezone.now()
                        delivery.last_error = ''
                delivery.save()
        self.stdout.write(self.style.SUCCESS('Notification queue processed.'))
