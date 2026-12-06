from django.conf import settings
from django.db import models


class Conversation(models.Model):
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='inquiries')
    seller = models.ForeignKey('sellers.SellerProfile', on_delete=models.PROTECT, related_name='conversations')
    listing = models.ForeignKey('listings.Listing', on_delete=models.PROTECT, null=True, blank=True)
    preferred_visit = models.CharField(max_length=200, blank=True)
    party_description = models.CharField(max_length=100, blank=True)
    share_buyer_phone = models.BooleanField(default=False)
    seller_replied_at = models.DateTimeField(null=True, blank=True)
    buyer_read_id = models.PositiveBigIntegerField(default=0)
    seller_read_id = models.PositiveBigIntegerField(default=0)
    last_message_id = models.PositiveBigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['buyer', 'listing'], condition=models.Q(listing__isnull=False), name='unique_buyer_listing_thread'),
            models.UniqueConstraint(fields=['buyer', 'seller'], condition=models.Q(listing__isnull=True), name='unique_buyer_seller_thread'),
        ]


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    text = models.TextField(max_length=5000)
    client_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['id']
        constraints = [models.UniqueConstraint(fields=['conversation', 'sender', 'client_id'], name='unique_message_retry')]
