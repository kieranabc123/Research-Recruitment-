from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0004_participantprofile_course_participantprofile_modules_and_more"),
    ]

    operations = [
        migrations.RemoveField(model_name="participantprofile", name="course"),
        migrations.RemoveField(model_name="participantprofile", name="year"),
        migrations.RemoveField(model_name="participantprofile", name="modules"),
        migrations.RemoveField(model_name="participantprofile", name="skills"),
    ]
