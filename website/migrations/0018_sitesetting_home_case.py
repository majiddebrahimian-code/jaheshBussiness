from django.db import migrations, models
class Migration(migrations.Migration):
    dependencies = [("website", "0017_career_assigned_to_career_internal_note_and_more")]
    operations = [
        migrations.AddField(model_name="sitesetting", name="home_case_kicker", field=models.CharField(blank=True, max_length=120, verbose_name="زیرعنوان بخش مسیر رشد")), migrations.AddField(model_name="sitesetting", name="home_case_title", field=models.CharField(blank=True, max_length=220, verbose_name="عنوان بخش مسیر رشد")), migrations.AddField(model_name="sitesetting", name="home_case_body", field=models.TextField(blank=True, verbose_name="توضیحات بخش مسیر رشد")),
        migrations.AddField(model_name="sitesetting", name="home_case_item_one", field=models.CharField(blank=True,max_length=220,verbose_name="مورد اول مسیر رشد")), migrations.AddField(model_name="sitesetting", name="home_case_item_two", field=models.CharField(blank=True,max_length=220,verbose_name="مورد دوم مسیر رشد")), migrations.AddField(model_name="sitesetting", name="home_case_item_three", field=models.CharField(blank=True,max_length=220,verbose_name="مورد سوم مسیر رشد")),
        migrations.AddField(model_name="sitesetting", name="home_case_image", field=models.ImageField(blank=True,null=True,upload_to="home_case/",verbose_name="تصویر بخش مسیر رشد")), migrations.AddField(model_name="sitesetting", name="home_case_button_text", field=models.CharField(blank=True,max_length=100,verbose_name="متن دکمه بخش مسیر رشد")),
    ]
