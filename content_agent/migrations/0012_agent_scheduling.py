from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [('content_agent', '0011_alter_contentjob_current_stage_and_more')]
    operations = [
        migrations.CreateModel(name='AgentExecution', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('token', models.CharField(max_length=36, unique=True)),
            ('status', models.CharField(db_index=True, default='running', max_length=20)),
            ('started_at', models.DateTimeField()),
            ('finished_at', models.DateTimeField(blank=True, null=True)),
            ('report', models.JSONField(blank=True, default=dict)),
            ('error_message', models.TextField(blank=True, default='')),
            ('account', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='executions', to='content_agent.sourceaccount')),
        ], options={'ordering': ['-started_at']}),
        migrations.CreateModel(name='AgentScheduleLease', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('token', models.CharField(blank=True, default='', max_length=36)),
            ('expires_at', models.DateTimeField(blank=True, null=True)),
            ('last_attempt_at', models.DateTimeField(blank=True, null=True)),
            ('account', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='schedule_lease', to='content_agent.sourceaccount')),
        ]),
    ]
