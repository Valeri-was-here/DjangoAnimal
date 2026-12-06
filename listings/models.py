from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone
from core.storage import private_storage, upload_name, validate_image


class Species(models.TextChoices):
    DOG = 'dog', 'Куче'
    CAT = 'cat', 'Котка'
    REPTILE = 'reptile', 'Влечуго'
    FISH = 'fish', 'Риба'


class Breed(models.Model):
    species = models.CharField(max_length=10, choices=Species.choices)
    name = models.CharField(max_length=100)
    class Meta:
        ordering = ['name']
        constraints = [models.UniqueConstraint(fields=['species', 'name'], name='unique_species_breed')]
    def __str__(self):
        return self.name


class City(models.Model):
    name = models.CharField(max_length=100, unique=True)
    class Meta:
        ordering = ['name']
    def __str__(self):
        return self.name


class ParentAnimal(models.Model):
    seller = models.ForeignKey('sellers.SellerProfile', on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    species = models.CharField(max_length=10, choices=Species.choices)
    sex = models.CharField(max_length=10, choices=[('male', 'Male'), ('female', 'Female')])
    birth_date = models.DateField(null=True, blank=True)
    health_summary = models.TextField(blank=True, max_length=3000)
    on_site = models.BooleanField(default=False)
    def __str__(self):
        return self.name


class Litter(models.Model):
    seller = models.ForeignKey('sellers.SellerProfile', on_delete=models.PROTECT, related_name='litters')
    name = models.CharField(max_length=100)
    species = models.CharField(max_length=10, choices=Species.choices)
    expected_date = models.DateField(null=True, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    declared_size = models.PositiveSmallIntegerField(null=True, blank=True)
    mother = models.ForeignKey(ParentAnimal, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    father = models.ForeignKey(ParentAnimal, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    def clean(self):
        for field, sex in [('mother', 'female'), ('father', 'male')]:
            parent = getattr(self, field)
            if parent and (parent.seller_id != self.seller_id or parent.species != self.species or parent.sex != sex):
                raise ValidationError({field: 'Parent must match seller, species and sex.'})
        if self.birth_date and self.birth_date > timezone.localdate():
            raise ValidationError({'birth_date': 'Use expected_date for an upcoming litter.'})
    def __str__(self):
        return self.name


class Animal(models.Model):
    seller = models.ForeignKey('sellers.SellerProfile', on_delete=models.PROTECT, related_name='animals')
    name = models.CharField(max_length=100, blank=True)
    species = models.CharField(max_length=10, choices=Species.choices, default=Species.DOG)
    breed = models.ForeignKey(Breed, on_delete=models.PROTECT, null=True, blank=True)
    sex = models.CharField(max_length=10, choices=[('male', 'Male'), ('female', 'Female'), ('unknown', 'Unknown')], default='unknown')
    birth_date = models.DateField(null=True, blank=True)
    litter = models.ForeignKey(Litter, on_delete=models.PROTECT, null=True, blank=True, related_name='animals')
    microchip = models.CharField(max_length=15, unique=True, null=True, blank=True, validators=[RegexValidator(r'^[0-9]{15}$', 'Use 15 digits.')])
    passport_number = models.CharField(max_length=80, blank=True)
    chipped_on = models.DateField(null=True, blank=True)
    vet_clinic = models.CharField(max_length=160, blank=True)
    pedigree = models.BooleanField(default=False)
    color = models.CharField(max_length=100, blank=True)
    adult_weight = models.CharField(max_length=100, blank=True)
    socialization = models.TextField(blank=True, max_length=3000)
    captive_bred = models.BooleanField(default=False)
    feeding_independently = models.BooleanField(default=False)
    cites_required = models.BooleanField(default=False)

    def clean(self):
        if self.birth_date and self.birth_date > timezone.localdate():
            raise ValidationError({'birth_date': 'Birth date cannot be in the future.'})
        if self.breed_id and self.breed.species != self.species:
            raise ValidationError({'breed': 'Breed does not match species.'})
        if self.litter_id and (self.litter.seller_id != self.seller_id or self.litter.species != self.species or (self.litter.birth_date and self.litter.birth_date != self.birth_date)):
            raise ValidationError({'litter': 'Litter must match seller, species and birth date.'})
        if self.chipped_on and (self.chipped_on > timezone.localdate() or (self.birth_date and self.chipped_on < self.birth_date)):
            raise ValidationError({'chipped_on': 'Invalid microchip date.'})

    def __str__(self):
        return self.name or f'Draft animal {self.pk}'


class ListingQuerySet(models.QuerySet):
    def public(self):
        return self.filter(status='published', seller__status='approved', seller__owner__is_active=True, availability__in=['available', 'in_talks'])

    def with_details(self):
        return self.select_related('seller', 'animal__breed', 'animal__litter__mother', 'animal__litter__father').prefetch_related('photos', 'animal__health_records')


class Listing(models.Model):
    seller = models.ForeignKey('sellers.SellerProfile', on_delete=models.PROTECT, related_name='listings')
    animal = models.OneToOneField(Animal, on_delete=models.PROTECT, related_name='listing')
    description = models.TextField(blank=True, max_length=10000)
    city = models.CharField(max_length=100, blank=True)
    locality = models.CharField(max_length=100, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    price_type = models.CharField(max_length=15, choices=[('sale', 'Sale'), ('adoption_fee', 'Adoption fee'), ('free_adoption', 'Free adoption')], default='sale')
    available_from = models.DateField(null=True, blank=True)
    visit_guidance = models.TextField(blank=True, max_length=3000)
    status = models.CharField(max_length=15, choices=[(v, v) for v in ['draft', 'pending_review', 'published', 'rejected', 'withdrawn']], default='draft', db_index=True)
    availability = models.CharField(max_length=15, choices=[(v, v) for v in ['available', 'in_talks', 'found_home']], default='available')
    version = models.PositiveIntegerField(default=1)
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    published_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    objects = ListingQuerySet.as_manager()
    class Meta:
        indexes = [models.Index(fields=['status', 'availability', '-published_at']), models.Index(fields=['city', 'price'])]
        constraints = [models.CheckConstraint(condition=models.Q(price__gte=0) | models.Q(price__isnull=True), name='listing_nonnegative_price')]
    def __str__(self):
        return str(self.animal)


class ListingPhoto(models.Model):
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name='photos')
    image = models.FileField(storage=private_storage, upload_to=upload_name, validators=[validate_image])
    position = models.PositiveSmallIntegerField(default=0)
    class Meta:
        ordering = ['position', 'id']


class AnimalDocument(models.Model):
    animal = models.ForeignKey(Animal, on_delete=models.CASCADE, related_name='documents')
    kind = models.CharField(max_length=20, choices=[(v, v) for v in ['passport', 'vaccination', 'pedigree', 'origin', 'cites']])
    image = models.FileField(storage=private_storage, upload_to=upload_name, validators=[validate_image])
    created_at = models.DateTimeField(auto_now_add=True)


class HealthRecord(models.Model):
    animal = models.ForeignKey(Animal, on_delete=models.CASCADE, related_name='health_records')
    kind = models.CharField(max_length=20, choices=[(v, v) for v in ['vaccination', 'deworming', 'microchip', 'passport', 'examination']])
    date = models.DateField()
    description = models.CharField(max_length=500)
    veterinarian = models.CharField(max_length=160, blank=True)
    planned = models.BooleanField(default=False)
    class Meta:
        ordering = ['date', 'id']
    def clean(self):
        if not self.planned and self.date and self.date > timezone.localdate():
            raise ValidationError({'date': 'Future procedures must be marked planned.'})
        if self.date and self.animal.birth_date and self.date < self.animal.birth_date:
            raise ValidationError({'date': 'Procedure cannot precede birth.'})


class ListingDecision(models.Model):
    listing = models.ForeignKey(Listing, on_delete=models.PROTECT, related_name='decisions')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    version = models.PositiveIntegerField()
    outcome = models.CharField(max_length=15, choices=[('published', 'Published'), ('rejected', 'Rejected')])
    reason = models.TextField(max_length=3000)
    created_at = models.DateTimeField(auto_now_add=True)
