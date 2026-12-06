from pathlib import Path
from uuid import uuid4
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from PIL import Image, UnidentifiedImageError


@deconstructible
class PrivateStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(base_url=None)

    @property
    def base_location(self):
        return settings.PRIVATE_MEDIA_ROOT

    @property
    def location(self):
        return str(Path(settings.PRIVATE_MEDIA_ROOT).resolve())

    def url(self, name):
        raise ValueError('Private evidence has no public URL.')


def upload_name(instance, filename):
    return f'{instance._meta.app_label}/{uuid4().hex}{Path(filename).suffix.lower()}'


def validate_image(upload):
    if upload.size > 10 * 1024 * 1024:
        raise ValidationError('Maximum image size is 10 MB.')
    if Path(upload.name).suffix.lower() not in ('.jpg', '.jpeg', '.png', '.webp'):
        raise ValidationError('Use JPEG, PNG or WebP images.')
    try:
        with Image.open(upload) as image:
            if image.format not in ('JPEG', 'PNG', 'WEBP') or image.width * image.height > 25_000_000:
                raise ValidationError('Use JPEG, PNG or WebP up to 25 megapixels.')
            image.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValidationError('Invalid image.')
    finally:
        upload.seek(0)


private_storage = PrivateStorage()
