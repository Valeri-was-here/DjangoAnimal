from django.conf import settings
from django.db import models
from core.storage import private_storage, upload_name, validate_image


class SellerProfile(models.Model):
    class Kind(models.TextChoices):
        BREEDER = 'breeder', 'Breeder'
        SHELTER = 'shelter', 'Shelter'
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        SUSPENDED = 'suspended', 'Suspended'
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='seller')
    name = models.CharField(max_length=160)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    city = models.CharField(max_length=100)
    locality = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True, max_length=10000)
    registration_number = models.CharField(max_length=80, unique=True)
    visit_guidance = models.TextField(blank=True, max_length=3000)
    established_year = models.PositiveSmallIntegerField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class SellerDocument(models.Model):
    seller = models.ForeignKey(SellerProfile, on_delete=models.CASCADE, related_name='documents')
    image = models.FileField(storage=private_storage, upload_to=upload_name, validators=[validate_image])
    created_at = models.DateTimeField(auto_now_add=True)


class SellerDecision(models.Model):
    seller = models.ForeignKey(SellerProfile, on_delete=models.PROTECT, related_name='decisions')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=12, choices=SellerProfile.Status.choices)
    reason = models.TextField(max_length=3000)
    created_at = models.DateTimeField(auto_now_add=True)
