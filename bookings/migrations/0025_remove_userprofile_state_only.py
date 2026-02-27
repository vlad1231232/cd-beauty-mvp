# UserProfile перенесён в accounts; таблицу не удаляем (управляется accounts).

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0024_salonphoto'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.DeleteModel(name='UserProfile'),
            ],
            database_operations=[],
        ),
    ]
