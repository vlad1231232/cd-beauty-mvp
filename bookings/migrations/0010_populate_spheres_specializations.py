# Generated manually

from django.db import migrations


def populate_spheres(apps, schema_editor):
    SalonSphere = apps.get_model('bookings', 'SalonSphere')
    spheres_data = [
        (1, 'Услуги', 'uslugi', 'Психология, клининг', '💼'),
        (2, 'Красота', 'krasota', 'Косметология, уход, депиляция, эпиляция, массаж, визаж, солярий', '💄'),
        (3, 'Здоровье', 'zdorovie', 'Офтальмология, медицина, анализы, подология, стоматология', '❤️'),
        (4, 'Спорт', 'sport', 'Фитнес, йога, единоборства, танцы', '🏋️'),
        (5, 'Аренда', 'arenda', 'Аренда, коворкинг', '🏢'),
        (6, 'Животные', 'zhivotnye', 'Груминг, ветеринария', '🐾'),
        (7, 'Авто', 'avto', 'Автошкола, автосервис, техосмотр', '🚗'),
        (8, 'Образование', 'obrazovanie', 'Курсы, репетиторство, обучение', '📚'),
    ]
    for order, name, slug, desc, icon in spheres_data:
        SalonSphere.objects.get_or_create(slug=slug, defaults={
            'name': name, 'description': desc, 'icon': icon, 'order': order
        })


def populate_specializations(apps, schema_editor):
    SalonSphere = apps.get_model('bookings', 'SalonSphere')
    SalonSpecialization = apps.get_model('bookings', 'SalonSpecialization')

    specializations = [
        ('uslugi', [
            ('Психология', 'psihologiya'),
            ('Клининг', 'klining'),
        ]),
        ('krasota', [
            ('Косметология, уход', 'kosmetologiya-uhod'),
            ('Депиляция, эпиляция', 'depilyatsiya-epilyatsiya'),
            ('Массаж', 'massazh'),
            ('Визаж', 'vizazh'),
            ('Солярий', 'solyariy'),
            ('Маникюр', 'manikyur'),
            ('Педикюр', 'pedikyur'),
            ('Парикмахерские услуги', 'parikmaherskie-uslugi'),
            ('Усы, борода', 'usy-boroda'),
        ]),
        ('zdorovie', [
            ('Офтальмология', 'oftalmologiya'),
            ('Медицина', 'meditsina'),
            ('Анализы', 'analizy'),
            ('Подология', 'podologiya'),
            ('Стоматология', 'stomatologiya'),
        ]),
        ('sport', [
            ('Фитнес', 'fitness'),
            ('Йога', 'yoga'),
            ('Единоборства', 'edinoborstva'),
            ('Танцы', 'tantcy'),
        ]),
        ('arenda', [
            ('Аренда помещений', 'arenda-pomescheniy'),
            ('Коворкинг', 'kovorking'),
        ]),
        ('zhivotnye', [
            ('Груминг', 'gruming'),
            ('Ветеринария', 'veterinariya'),
        ]),
        ('avto', [
            ('Автошкола', 'avtoshkola'),
            ('Автосервис', 'avtoservis'),
            ('Техосмотр', 'tehosmotr'),
        ]),
        ('obrazovanie', [
            ('Курсы', 'kursy'),
            ('Репетиторство', 'repetitorstvo'),
            ('Обучение', 'obuchenie'),
        ]),
    ]
    for sphere_slug, specs in specializations:
        try:
            sphere = SalonSphere.objects.get(slug=sphere_slug)
            for i, (name, slug) in enumerate(specs):
                SalonSpecialization.objects.get_or_create(
                    sphere=sphere, slug=slug,
                    defaults={'name': name, 'order': i}
                )
        except SalonSphere.DoesNotExist:
            pass


def reverse_specializations(apps, schema_editor):
    SalonSpecialization = apps.get_model('bookings', 'SalonSpecialization')
    SalonSpecialization.objects.all().delete()


def reverse_spheres(apps, schema_editor):
    SalonSphere = apps.get_model('bookings', 'SalonSphere')
    SalonSphere.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0009_add_salon_sphere_specialization'),
    ]

    operations = [
        migrations.RunPython(populate_spheres, reverse_spheres),
        migrations.RunPython(populate_specializations, reverse_specializations),
    ]
