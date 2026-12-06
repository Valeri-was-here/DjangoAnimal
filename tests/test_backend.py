from datetime import timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from tempfile import TemporaryDirectory
from uuid import uuid4
from PIL import Image
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail, signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from engagement.models import EmailDelivery, Favorite, Follow, ListingEvent, Notification, Review, SavedSearch
from engagement.services import saved_search_digests
from listings.models import Animal, AnimalDocument, Breed, HealthRecord, Listing, ListingPhoto
from listings.services import publication_errors, review_listing, submit_listing
from messaging.models import Conversation, Message
from sellers.models import SellerDocument, SellerProfile
from sellers.services import review_seller

User = get_user_model()


def image_file(name='animal.png'):
    buffer = BytesIO()
    Image.new('RGB', (12, 12), 'green').save(buffer, 'PNG')
    return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'], EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class BackendTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.files = TemporaryDirectory()
        cls.storage_settings = override_settings(PRIVATE_MEDIA_ROOT=cls.files.name)
        cls.storage_settings.enable()

    @classmethod
    def tearDownClass(cls):
        cls.storage_settings.disable()
        cls.files.cleanup()
        super().tearDownClass()

    def setUp(self):
        cache.clear()
        self.buyer = User.objects.create_user('buyer@example.com', 'LongPassword!82', display_name='Buyer', phone='+359881234567', email_verified=True)
        self.owner = User.objects.create_user('seller@example.com', 'LongPassword!82', display_name='Seller', email_verified=True)
        self.other = User.objects.create_user('other@example.com', 'LongPassword!82', display_name='Other', email_verified=True)
        self.staff = User.objects.create_superuser('staff@example.com', 'LongPassword!82', display_name='Reviewer', email_verified=True)
        self.seller = SellerProfile.objects.create(owner=self.owner, name='Test breeder', kind='breeder', city='София', registration_number='TEST-1', status='approved')
        SellerDocument.objects.create(seller=self.seller, image=image_file('registration.png'))
        self.breed = Breed.objects.create(species='dog', name='Test breed')
        animal = Animal.objects.create(seller=self.seller, name='Test animal', species='dog', breed=self.breed, birth_date=timezone.localdate()-timedelta(days=70),
                                       microchip='012345678901234', passport_number='BG123', chipped_on=timezone.localdate()-timedelta(days=30), vet_clinic='Test clinic')
        self.listing = Listing.objects.create(seller=self.seller, animal=animal, city='София', description='A documented animal.', price=Decimal('950'), available_from=timezone.localdate())
        for i in range(4):
            ListingPhoto.objects.create(listing=self.listing, image=image_file(), position=i)
        for kind in ['passport', 'vaccination']:
            AnimalDocument.objects.create(animal=animal, kind=kind, image=image_file())
        HealthRecord.objects.create(animal=animal, kind='vaccination', date=timezone.localdate()-timedelta(days=10), description='Recorded vaccination')

    def json(self, method, url, data=None, user=None):
        if user:
            self.client.force_login(user)
        return getattr(self.client, method)(url, data or {}, content_type='application/json')

    def publish(self):
        submit_listing(self.listing.pk, self.owner)
        review_listing(self.listing.pk, self.staff, 'published', 'Evidence reviewed.')
        self.listing.refresh_from_db()

    def inquire(self, consent=True):
        self.publish()
        response = self.json('post', '/api/v1/conversations/', {'listing_id': self.listing.pk, 'text': 'Can we visit?', 'client_id': str(uuid4()), 'share_buyer_phone': consent}, self.buyer)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['id']

    def test_registration_hashes_password_and_does_not_grant_roles(self):
        response = self.json('post', '/api/v1/auth/register/', {'email': ' New@Example.com ', 'display_name': 'New', 'password': 'StrongUnique!529', 'accept_terms': True, 'is_staff': True})
        self.assertEqual(response.status_code, 200, response.content)
        user = User.objects.get(email='new@example.com')
        self.assertTrue(user.check_password('StrongUnique!529'))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.email_verified)
        self.assertIsNotNone(user.terms_accepted_at)
        self.assertEqual(len(mail.outbox), 1)

    def test_registration_requires_terms_and_strong_password(self):
        response = self.json('post', '/api/v1/auth/register/', {'email': 'new@example.com', 'display_name': 'New', 'password': '123', 'accept_terms': False})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(email='new@example.com').exists())

    def test_case_insensitive_email_unique(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user('BUYER@EXAMPLE.COM', 'differentpassword')

    def test_csrf_required_for_login_and_mutations(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post('/api/v1/auth/login/', {'email': self.buyer.email, 'password': 'LongPassword!82'}, content_type='application/json')
        self.assertEqual(response.status_code, 403)
        token = client.get('/api/v1/auth/csrf/').json()['csrf_token']
        response = client.post('/api/v1/auth/login/', {'email': self.buyer.email, 'password': 'LongPassword!82'}, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)

    def test_profile_cannot_change_permissions_or_email(self):
        response = self.json('patch', '/api/v1/me/', {'is_superuser': True, 'email_verified': True}, self.buyer)
        self.assertEqual(response.status_code, 400)
        self.buyer.refresh_from_db()
        self.assertFalse(self.buyer.is_superuser)

    def test_email_verification_token_is_bound_to_email(self):
        token = signing.dumps({'id': self.other.pk, 'email': 'wrong@example.com'}, salt='verify-email')
        self.assertEqual(self.json('post', '/api/v1/auth/verify-email/', {'token': token}).status_code, 400)
        token = signing.dumps({'id': self.other.pk, 'email': self.other.email}, salt='verify-email')
        self.assertEqual(self.json('post', '/api/v1/auth/verify-email/', {'token': token}).status_code, 200)

    def test_login_throttling_and_generic_reset(self):
        for _ in range(10):
            self.assertEqual(self.json('post', '/api/v1/auth/login/', {'email': 'missing@example.com', 'password': 'bad'}).status_code, 400)
        self.assertEqual(self.json('post', '/api/v1/auth/login/', {'email': 'missing@example.com', 'password': 'bad'}).status_code, 429)
        cache.clear()
        one = self.json('post', '/api/v1/auth/password-reset/', {'email': self.buyer.email}).json()
        two = self.json('post', '/api/v1/auth/password-reset/', {'email': 'missing@example.com'}).json()
        self.assertEqual(one, two)

    def test_pending_seller_cannot_publish_or_self_approve(self):
        self.seller.status = 'pending'
        self.seller.save()
        with self.assertRaises(ValidationError):
            submit_listing(self.listing.pk, self.owner)
        self.owner.is_staff = self.owner.is_superuser = True
        self.owner.save()
        with self.assertRaises(ValidationError):
            review_seller(self.seller.pk, self.owner, 'approved', 'Self review')

    def test_seller_raw_documents_private(self):
        document = self.seller.documents.first()
        url = f'/api/v1/seller-documents/{document.pk}/'
        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.owner)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_publish_approved_complete_listing(self):
        self.assertEqual(publication_errors(self.listing), {})
        self.publish()
        response = self.client.get(f'/api/v1/listings/{self.listing.pk}/')
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertEqual(data['microchip'], '012345678901234')
        self.assertNotIn('documents', data)
        self.assertNotIn('phone', data['seller'])
        self.assertEqual(self.listing.decisions.count(), 1)
        self.assertEqual(ListingEvent.objects.filter(kind='published').count(), 1)

    def test_underage_rejected_at_submit_and_approval(self):
        animal = self.listing.animal
        animal.birth_date = timezone.localdate()-timedelta(days=55)
        animal.save()
        with self.assertRaises(ValidationError):
            submit_listing(self.listing.pk, self.owner)
        animal.birth_date = timezone.localdate()-timedelta(days=56)
        animal.save()
        submit_listing(self.listing.pk, self.owner)
        self.seller.status = 'suspended'
        self.seller.save()
        with self.assertRaises(ValidationError):
            review_listing(self.listing.pk, self.staff, 'published', 'Reviewed')

    def test_missing_documents_and_photos_block_submission(self):
        self.listing.photos.first().delete()
        self.listing.animal.documents.all().delete()
        errors = publication_errors(self.listing)
        self.assertIn('documents', errors)
        self.assertIn('photos', errors)

    def test_future_health_procedure_must_be_planned(self):
        self.client.force_login(self.owner)
        url = f'/api/v1/me/listings/{self.listing.pk}/health-records/'
        data = {'kind': 'vaccination', 'date': str(timezone.localdate()+timedelta(days=10)), 'description': 'Future dose', 'planned': False}
        self.assertEqual(self.json('post', url, data).status_code, 400)
        data['planned'] = True
        self.assertEqual(self.json('post', url, data).status_code, 200)
        self.assertEqual(self.listing.animal.health_records.filter(planned=False, kind='vaccination').count(), 1)

    def test_listing_ownership_and_readonly_status(self):
        url = f'/api/v1/me/listings/{self.listing.pk}/'
        self.assertEqual(self.json('patch', url, {'description': 'Hijack'}, self.other).status_code, 404)
        self.assertEqual(self.json('patch', url, {'status': 'published'}, self.owner).status_code, 400)

    def test_draft_partial_save_and_material_edit_invalidates_review(self):
        self.publish()
        response = self.json('patch', f'/api/v1/me/listings/{self.listing.pk}/', {'animal': {'name': 'New name'}}, self.owner)
        self.assertEqual(response.status_code, 200, response.content)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, 'draft')
        self.assertEqual(self.client.get('/api/v1/listings/').json()['count'], 0)
        self.assertEqual(self.listing.animal.name, 'New name')

    def test_blank_draft_can_be_created(self):
        response = self.json('post', '/api/v1/me/listings/', {}, self.owner)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['status'], 'draft')

    def test_invalid_upload_rejected_and_valid_upload_invalidates(self):
        self.publish()
        self.client.force_login(self.owner)
        url = f'/api/v1/me/listings/{self.listing.pk}/photos/'
        bad = SimpleUploadedFile('fake.png', b'not an image', content_type='image/png')
        self.assertEqual(self.client.post(url, {'image': bad}).status_code, 400)
        response = self.client.post(url, {'image': image_file()})
        self.assertEqual(response.status_code, 200, response.content)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, 'draft')

    def test_animal_documents_and_draft_photos_do_not_leak(self):
        photo = self.listing.photos.first()
        doc = self.listing.animal.documents.first()
        self.assertEqual(self.client.get(f'/api/v1/listing-photos/{photo.pk}/').status_code, 404)
        self.assertEqual(self.client.get(f'/api/v1/animal-documents/{doc.pk}/').status_code, 401)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(f'/api/v1/animal-documents/{doc.pk}/').status_code, 404)

    def test_public_filters_counts_and_suspension(self):
        self.publish()
        query = '?species=dog&min_price=900&max_price=1000&age_band=under_6m'
        self.assertEqual(self.client.get('/api/v1/listings/'+query).json()['count'], 1)
        self.assertEqual(self.client.get('/api/v1/listings/facets/'+query).json()['count'], 1)
        for query in ['?min_price=NaN', '?min_price=1000&max_price=1', '?sort=arbitrary', '?species=bird', '?breed=wrong', '?unknown=1']:
            self.assertEqual(self.client.get('/api/v1/listings/'+query).status_code, 400)
        self.seller.status = 'suspended'
        self.seller.save()
        self.assertEqual(self.client.get('/api/v1/listings/').json()['count'], 0)
        self.assertEqual(self.client.get(f'/api/v1/listings/{self.listing.pk}/').status_code, 404)

    def test_favorites_idempotent_private_and_close_retention(self):
        self.publish()
        url = f'/api/v1/me/favorites/{self.listing.pk}/'
        for _ in range(2):
            self.assertEqual(self.json('put', url, user=self.buyer).status_code, 200)
        self.assertEqual(Favorite.objects.count(), 1)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get('/api/v1/me/favorites/').json()['count'], 0)
        self.json('post', f'/api/v1/me/listings/{self.listing.pk}/availability/', {'availability': 'found_home'}, self.owner)
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get('/api/v1/me/favorites/').json()['count'], 1)
        Listing.objects.filter(pk=self.listing.pk).update(closed_at=timezone.now()-timedelta(days=61))
        self.assertEqual(self.client.get('/api/v1/me/favorites/').json()['count'], 0)
        self.assertEqual(self.json('delete', url).status_code, 200)

    def test_saved_search_validation_and_account_isolation(self):
        data = {'name': 'Dogs', 'filters': {'species': 'dog', 'max_price': '1000'}, 'alerts_enabled': True}
        response = self.json('post', '/api/v1/me/searches/', data, self.buyer)
        self.assertEqual(response.status_code, 200, response.content)
        pk = response.json()['id']
        self.assertEqual(self.json('patch', f'/api/v1/me/searches/{pk}/', {'name': 'Hijack'}, self.other).status_code, 404)
        data['filters'] = {'species': 'bird'}
        self.assertEqual(self.json('post', '/api/v1/me/searches/', data, self.buyer).status_code, 400)

    def test_inquiry_and_message_retries_idempotent(self):
        self.publish()
        data = {'listing_id': self.listing.pk, 'text': 'Can we visit?', 'client_id': str(uuid4())}
        first = self.json('post', '/api/v1/conversations/', data, self.buyer)
        second = self.json('post', '/api/v1/conversations/', data)
        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(first.json()['id'], second.json()['id'])
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 1)
        self.assertEqual(Notification.objects.filter(kind='message').count(), 1)

    def test_conversations_cannot_be_read_or_written_by_outsiders(self):
        pk = self.inquire()
        self.client.force_login(self.other)
        for url in [f'/api/v1/conversations/{pk}/', f'/api/v1/conversations/{pk}/messages/']:
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.json('post', f'/api/v1/conversations/{pk}/messages/', {'text': 'Intruder', 'client_id': str(uuid4())}).status_code, 404)

    def test_phone_requires_consent_and_real_seller_reply_and_revokes(self):
        pk = self.inquire(consent=True)
        self.client.force_login(self.owner)
        url = f'/api/v1/conversations/{pk}/'
        self.assertIsNone(self.client.get(url).json()['buyer_phone'])
        response = self.json('post', url+'messages/', {'text': 'Yes, welcome.', 'client_id': str(uuid4())})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.client.get(url).json()['buyer_phone'], self.buyer.phone)
        self.assertEqual(self.json('patch', url+'phone-consent/', {'share_buyer_phone': False}, self.buyer).status_code, 200)
        self.client.force_login(self.owner)
        self.assertIsNone(self.client.get(url).json()['buyer_phone'])

    def test_phone_without_consent_stays_private_after_reply(self):
        pk = self.inquire(consent=False)
        self.json('post', f'/api/v1/conversations/{pk}/messages/', {'text': 'Reply', 'client_id': str(uuid4())}, self.owner)
        self.assertIsNone(self.client.get(f'/api/v1/conversations/{pk}/').json()['buyer_phone'])

    def test_read_position_is_own_and_cannot_move_backwards(self):
        pk = self.inquire()
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get('/api/v1/me/counts/').json()['unread_conversations'], 1)
        self.assertEqual(self.json('post', f'/api/v1/conversations/{pk}/read/', {}).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/me/counts/').json()['unread_conversations'], 0)
        self.json('post', f'/api/v1/conversations/{pk}/read/', {'message_id': 0})
        self.assertEqual(self.client.get('/api/v1/me/counts/').json()['unread_conversations'], 0)
        self.assertEqual(self.json('post', f'/api/v1/conversations/{pk}/read/', {'message_id': 999999}).status_code, 400)

    def test_reviews_require_replied_conversation_and_moderation(self):
        self.publish()
        url = f'/api/v1/sellers/{self.seller.pk}/reviews/'
        self.assertEqual(self.json('post', url, {'text': 'Review'}, self.buyer).status_code, 403)
        thread = Conversation.objects.create(buyer=self.buyer, seller=self.seller, listing=self.listing, seller_replied_at=timezone.now())
        response = self.json('post', url, {'text': 'Helpful conversation'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(url).json()['count'], 0)
        Review.objects.filter(pk=response.json()['id']).update(approved=True)
        result = self.client.get(url).json()['results'][0]
        self.assertFalse(result['verified_purchase'])

    def test_notification_delivery_deduplication_and_optout(self):
        self.inquire()
        self.assertEqual(EmailDelivery.objects.count(), 1)
        self.owner.notify_messages = False
        self.owner.save()
        call_command('deliver_notifications', stdout=StringIO())
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(EmailDelivery.objects.get().attempts, 5)

    def test_daily_digest_is_not_queued_twice(self):
        self.publish()
        SavedSearch.objects.create(user=self.buyer, name='Dogs', filters={'species': 'dog'})
        saved_search_digests()
        saved_search_digests()
        self.assertEqual(Notification.objects.filter(user=self.buyer, kind='saved_search').count(), 1)

    def test_catalog_seed_is_idempotent(self):
        call_command('seed_catalog', stdout=StringIO())
        before = Breed.objects.count()
        call_command('seed_catalog', stdout=StringIO())
        self.assertEqual(before, Breed.objects.count())

    def test_admin_private_document_pages_render_without_public_urls(self):
        self.client.force_login(self.staff)
        for model, obj in [('sellers_sellerdocument', self.seller.documents.first()), ('listings_animaldocument', self.listing.animal.documents.first()), ('listings_listingphoto', self.listing.photos.first())]:
            response = self.client.get(reverse('admin:'+model+'_change', args=[obj.pk]))
            self.assertEqual(response.status_code, 200, response.content[:200])

    def test_password_reset_changes_password_and_cannot_replay(self):
        uid = urlsafe_base64_encode(force_bytes(self.buyer.pk))
        token = default_token_generator.make_token(self.buyer)
        data = {'uid': uid, 'token': token, 'new_password1': 'NewLongPassword!849', 'new_password2': 'NewLongPassword!849'}
        self.assertEqual(self.json('post', '/api/v1/auth/password-reset/confirm/', data).status_code, 200)
        self.buyer.refresh_from_db()
        self.assertTrue(self.buyer.check_password('NewLongPassword!849'))
        self.assertEqual(self.json('post', '/api/v1/auth/password-reset/confirm/', data).status_code, 400)

    def test_email_change_requires_password_and_verification(self):
        url = '/api/v1/me/email/'
        self.assertEqual(self.json('post', url, {'email': 'new@example.com', 'password': 'wrong'}, self.buyer).status_code, 403)
        self.assertEqual(self.json('post', url, {'email': 'new@example.com', 'password': 'LongPassword!82'}).status_code, 200)
        self.buyer.refresh_from_db()
        self.assertEqual(self.buyer.email, 'buyer@example.com')
        token = mail.outbox[-1].body.split('?token=')[1]
        self.assertEqual(self.json('post', '/api/v1/auth/email-change/confirm/', {'token': token}).status_code, 200)
        self.buyer.refresh_from_db()
        self.assertEqual(self.buyer.email, 'new@example.com')
        self.assertTrue(self.buyer.email_verified)
        self.assertEqual(self.json('post', '/api/v1/auth/email-change/confirm/', {'token': token}).status_code, 400)

    def test_seller_application_cannot_self_verify(self):
        data = {'name': 'New shelter', 'kind': 'shelter', 'city': 'Варна', 'registration_number': 'TEST-2', 'status': 'approved'}
        response = self.json('post', '/api/v1/me/seller/', data, self.other)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['status'], 'pending')
        profile = SellerProfile.objects.get(owner=self.other)
        with self.assertRaises(ValidationError):
            review_seller(profile.pk, self.staff, 'approved', 'Reviewed')
        self.client.post('/api/v1/me/seller/documents/', {'image': image_file()})
        review_seller(profile.pk, self.staff, 'approved', 'Evidence reviewed')
        profile.refresh_from_db()
        self.assertEqual(profile.status, 'approved')

    def test_seller_profile_edit_removes_publication_until_rereview(self):
        self.publish()
        response = self.json('patch', '/api/v1/me/seller/', {'name': 'Changed identity'}, self.owner)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['status'], 'pending')
        self.assertEqual(self.client.get('/api/v1/listings/').json()['count'], 0)
        review_seller(self.seller.pk, self.staff, 'approved', 'Reviewed new identity')
        self.assertEqual(self.client.get('/api/v1/listings/').json()['count'], 0)
        self.seller.status = 'suspended'
        self.seller.save()
        self.assertEqual(self.json('patch', '/api/v1/me/seller/', {'name': 'Try again'}).json()['status'], 'suspended')

    def test_exotic_requires_origin_independence_and_declared_cites(self):
        animal = self.listing.animal
        animal.species, animal.breed = 'reptile', None
        animal.microchip, animal.passport_number = None, ''
        animal.save()
        self.assertIn('origin', publication_errors(self.listing))
        animal.captive_bred, animal.feeding_independently, animal.cites_required = True, True, True
        animal.save()
        AnimalDocument.objects.create(animal=animal, kind='origin', image=image_file())
        self.assertIn('cites', publication_errors(self.listing))
        AnimalDocument.objects.create(animal=animal, kind='cites', image=image_file())
        self.assertEqual(publication_errors(self.listing), {})

    def test_shelter_pricing_and_free_adoption_validation(self):
        self.seller.kind = 'shelter'
        self.seller.save()
        self.assertIn('price_type', publication_errors(self.listing))
        self.listing.price_type = 'free_adoption'
        self.assertIn('price', publication_errors(self.listing))
        self.listing.price = Decimal('0.00')
        self.assertEqual(publication_errors(self.listing), {})

    def test_completed_health_record_before_birth_blocks_publication(self):
        HealthRecord.objects.filter(animal=self.listing.animal).update(date=self.listing.animal.birth_date-timedelta(days=1))
        with self.assertRaises(ValidationError):
            submit_listing(self.listing.pk, self.owner)

    def test_nested_media_ids_cannot_target_another_listing(self):
        self.json('post', '/api/v1/me/listings/', {}, self.owner)
        second = Listing.objects.exclude(pk=self.listing.pk).get()
        photo = self.listing.photos.first()
        health = self.listing.animal.health_records.first()
        self.assertEqual(self.json('delete', f'/api/v1/me/listings/{second.pk}/photos/{photo.pk}/').status_code, 404)
        self.assertEqual(self.json('delete', f'/api/v1/me/listings/{second.pk}/health-records/{health.pk}/').status_code, 404)

    def test_health_record_item_route_updates_actual_health_record(self):
        record = self.listing.animal.health_records.first()
        url = f'/api/v1/me/listings/{self.listing.pk}/health-records/{record.pk}/'
        response = self.json('patch', url, {'description': 'Corrected description'}, self.owner)
        self.assertEqual(response.status_code, 200, response.content)
        record.refresh_from_db()
        self.assertEqual(record.description, 'Corrected description')

    def test_follows_notify_real_publication_once(self):
        self.assertEqual(self.json('put', f'/api/v1/me/follows/{self.seller.pk}/', user=self.buyer).status_code, 200)
        self.json('put', f'/api/v1/me/follows/{self.seller.pk}/')
        self.publish()
        self.assertEqual(Follow.objects.count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.buyer, kind='published').count(), 1)

    def test_price_drop_notification_only_after_review(self):
        self.publish()
        Favorite.objects.create(user=self.buyer, listing=self.listing)
        response = self.json('patch', f'/api/v1/me/listings/{self.listing.pk}/', {'price': '900.00'}, self.owner)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(Notification.objects.filter(kind='price_drop').exists())
        submit_listing(self.listing.pk, self.owner)
        review_listing(self.listing.pk, self.staff, 'published', 'Price reviewed')
        self.assertEqual(Notification.objects.filter(user=self.buyer, kind='price_drop').count(), 1)

    def test_public_photo_is_reencoded_without_metadata(self):
        self.client.force_login(self.owner)
        response = self.client.post(f'/api/v1/me/listings/{self.listing.pk}/photos/', {'image': image_file()})
        photo = ListingPhoto.objects.get(pk=response.json()['id'])
        with photo.image.open('rb') as upload, Image.open(upload) as image:
            self.assertEqual(image.format, 'JPEG')
            self.assertFalse(image.getexif())

    def test_get_requests_do_not_change_engagement_state(self):
        self.publish()
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(f'/api/v1/me/favorites/{self.listing.pk}/').status_code, 405)
        self.assertEqual(self.client.get('/api/v1/auth/logout/').status_code, 405)
        self.assertEqual(Favorite.objects.count(), 0)
        self.assertEqual(self.client.get('/api/v1/me/').status_code, 200)

    def test_inquiry_requires_verified_email_and_cannot_target_self(self):
        self.publish()
        data = {'listing_id': self.listing.pk, 'text': 'Hello', 'client_id': str(uuid4())}
        self.assertEqual(self.json('post', '/api/v1/conversations/', data, self.owner).status_code, 400)
        self.buyer.email_verified = False
        self.buyer.save()
        self.assertEqual(self.json('post', '/api/v1/conversations/', data, self.buyer).status_code, 403)

    def test_changed_text_cannot_reuse_message_client_id(self):
        pk = self.inquire()
        data = {'text': 'First', 'client_id': str(uuid4())}
        url = f'/api/v1/conversations/{pk}/messages/'
        self.assertEqual(self.json('post', url, data, self.owner).status_code, 200)
        data['text'] = 'Different'
        self.assertEqual(self.json('post', url, data).status_code, 409)

    def test_notification_read_is_account_owned(self):
        self.inquire()
        notification = Notification.objects.filter(user=self.owner).get()
        self.assertEqual(self.json('post', f'/api/v1/me/notifications/{notification.pk}/read/', user=self.other).status_code, 404)

    def test_saved_search_toggle_suppresses_previously_queued_mail(self):
        self.publish()
        search = SavedSearch.objects.create(user=self.buyer, name='Dogs', filters={'species': 'dog'})
        saved_search_digests()
        search.alerts_enabled = False
        search.save()
        call_command('deliver_notifications', stdout=StringIO())
        self.assertEqual(len(mail.outbox), 0)

    def test_user_admin_add_form_renders(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('admin:accounts_user_add')).status_code, 200)

    def test_public_card_queries_are_bounded(self):
        self.publish()
        # Count, listing rows, photos and health records; no query per card.
        with self.assertNumQueries(4):
            response = self.client.get('/api/v1/listings/')
            self.assertEqual(response.status_code, 200)

    def test_empty_saved_search_matches_all(self):
        response = self.json('post', '/api/v1/me/searches/', {'name': 'All pets', 'filters': {}, 'alerts_enabled': False}, self.buyer)
        self.assertEqual(response.status_code, 200, response.content)

    def test_parent_and_litter_records_are_owner_scoped(self):
        response = self.json('post', '/api/v1/me/breeding/parents/', {'name': 'Mother', 'species': 'dog', 'sex': 'female', 'on_site': True}, self.owner)
        self.assertEqual(response.status_code, 200, response.content)
        parent_id = response.json()['id']
        response = self.json('post', '/api/v1/me/breeding/litters/', {'name': 'Litter A', 'species': 'dog', 'birth_date': str(self.listing.animal.birth_date), 'mother': parent_id}, self.owner)
        self.assertEqual(response.status_code, 200, response.content)
        litter_id = response.json()['id']
        self.assertEqual(self.json('patch', f'/api/v1/me/breeding/litters/{litter_id}/', {'name': 'Hijack'}, self.other).status_code, 404)

    def test_malformed_json_and_unknown_upload_routes_are_rejected(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.patch('/api/v1/me/', '[', content_type='application/json').status_code, 400)
        self.assertEqual(self.client.post(f'/api/v1/me/listings/{self.listing.pk}/anything/').status_code, 404)

    def test_home_and_seller_page_data(self):
        self.publish()
        self.json('post', '/api/v1/me/recent-views/', {'listing_id': self.listing.pk}, self.buyer)
        data = self.client.get('/api/v1/home/').json()
        self.assertEqual(len(data['recently_viewed']), 1)
        self.assertEqual(data['count'], 1)
        data = self.client.get(f'/api/v1/sellers/{self.seller.pk}/').json()
        self.assertEqual(data['listing_count'], 1)

    def test_closed_favorite_photo_retention_and_idempotent_close(self):
        self.publish()
        Favorite.objects.create(user=self.buyer, listing=self.listing)
        url = f'/api/v1/me/listings/{self.listing.pk}/availability/'
        self.json('post', url, {'availability': 'found_home'}, self.owner)
        self.listing.refresh_from_db()
        closed_at = self.listing.closed_at
        self.json('post', url, {'availability': 'found_home'})
        self.listing.refresh_from_db()
        self.assertEqual(closed_at, self.listing.closed_at)
        photo_url = f'/api/v1/listing-photos/{self.listing.photos.first().pk}/'
        self.client.force_login(self.buyer)
        response = self.client.get(photo_url)
        self.assertEqual(response.status_code, 200)
        response.close()
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(photo_url).status_code, 404)
