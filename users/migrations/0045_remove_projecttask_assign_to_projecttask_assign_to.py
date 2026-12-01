
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def copy_assign_to_data(apps, schema_editor):
    ProjectTask = apps.get_model('users', 'ProjectTask')

    old_field = ProjectTask._meta.get_field('assign_to')
    through_model = old_field.remote_field.through

    source_field = old_field.m2m_field_name()
    target_field = old_field.m2m_reverse_field_name()

    for task in ProjectTask.objects.all().iterator():
        assignment = (
            through_model.objects
            .filter(**{f'{source_field}_id': task.pk})
            .order_by(f'{target_field}_id')
            .first()
        )

        if assignment:
            developer_id = getattr(
                assignment, f'{target_field}_id'
            )

            ProjectTask.objects.filter(pk=task.pk).update(
                assign_to_new_id=developer_id
            )


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0044_remove_projecttask_assign_by'),
    ]

    operations = [
        migrations.AddField(
            model_name='projecttask',
            name='assign_to_new',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='+',
                to=settings.AUTH_USER_MODEL,
            ),
        ),

        migrations.RunPython(
            copy_assign_to_data,
            migrations.RunPython.noop,
        ),

        migrations.RemoveField(
            model_name='projecttask',
            name='assign_to',
        ),

        migrations.RenameField(
            model_name='projecttask',
            old_name='assign_to_new',
            new_name='assign_to',
        ),

        migrations.AlterField(
            model_name='projecttask',
            name='assign_to',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='assigned_tasks',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]

