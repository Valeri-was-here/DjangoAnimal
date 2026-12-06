from django.core.management.base import BaseCommand
from listings.models import Breed, City


class Command(BaseCommand):
    help = 'Idempotently seed editable city and breed choices; creates no sellers or listings.'
    def handle(self, *args, **options):
        for name in ['София', 'Пловдив', 'Варна', 'Бургас', 'Русе', 'Стара Загора', 'Велико Търново', 'Банско', 'Самоков', 'Плевен']:
            City.objects.get_or_create(name=name)
        for species, names in {
            'dog': ['Голдън ретривър', 'Лабрадор ретривър', 'Немска овчарка', 'Френски булдог', 'Бигъл', 'Сибирско хъски', 'Каракачанско куче', 'Смесена порода'],
            'cat': ['Британска късокосместа', 'Мейн кун', 'Смесена порода'],
            'reptile': ['Леопардов гекон', 'Брадата агама'],
            'fish': ['Бета'],
        }.items():
            for name in names:
                Breed.objects.get_or_create(species=species, name=name)
        self.stdout.write(self.style.SUCCESS('Reference catalog ready.'))
