from django.db import models
from django.contrib.auth.models import User, Permission
from django.contrib.contenttypes.models import ContentType
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

class ContractType(models.Model):
    name = models.CharField(max_length=100, verbose_name="Όνομα Τύπου")
    has_retention = models.BooleanField(default=False, verbose_name="Εμφάνιση στις Ανανεώσεις;")
    # Νέο πεδίο για την απενεργοποίηση
    is_active = models.BooleanField(default=True, verbose_name="Ενεργό", help_text="Αν το ξετσεκάρετε, δεν θα εμφανίζεται στις νέες καταχωρήσεις.")

    class Meta:
        verbose_name = "Τύπος Συμβολαίου"
        verbose_name_plural = "Τύποι Συμβολαίων"

    def __str__(self):
        return self.name

class Contract(models.Model):
    CONNECTION_CHOICES = [
        ('PORT_IN', 'PORT IN'),
        ('P2P', 'P2P'),
        ('NEW', 'NEW'),
        ('NONE', '---'),
    ]
    
    DEVICE_CHOICES = [
        ('SIMO', 'SIMO'),
        ('HANDSET', 'HANDSET'),
    ]
    
    device_type = models.CharField(
        max_length=10, 
        choices=DEVICE_CHOICES, 
        default='SIMO', 
        blank=True, 
        verbose_name="Είδος (SIMO/HANDSET)"
    )
    
    POINT_CHOICES = [
        (0.5, '0.5 Πόντοι'), (1.0, '1 Πόντος'), (1.5, '1.5 Πόντοι'),
        (2.0, '2 Πόντοι'), (2.5, '2.5 Πόντοι'), (3.0, '3 Πόντοι'),
        (3.5, '3.5 Πόντοι'), (4.0, '4 Πόντοι'), (4.5, '4.5 Πόντοι'),
        (5.0, '5 Πόντοι'),
    ]

    date = models.DateField(default=timezone.now, verbose_name="Ημερομηνία")
    # ΑΛΛΑΓΗ: Σύνδεση με το νέο μοντέλο
    type = models.ForeignKey(ContractType, on_delete=models.PROTECT, verbose_name="Τύπος")
    
    connection_type = models.CharField(max_length=10, choices=CONNECTION_CHOICES, default='NONE', blank=True, verbose_name="Τύπος Σύνδεσης")
    program_name = models.CharField(max_length=200, blank=True, null=True, verbose_name="Όνομα Προγράμματος")
    full_name = models.CharField(max_length=200, verbose_name="Ονοματεπώνυμο Πελάτη")
    afm = models.CharField(max_length=9, blank=True, null=True, verbose_name="ΑΦΜ")
    phone = models.CharField(max_length=15, blank=True, null=True, verbose_name="Τηλέφωνο")
    points = models.FloatField(choices=POINT_CHOICES, default=0.0, verbose_name="Πόντοι")
    duration_months = models.IntegerField(null=True, blank=True, verbose_name="Διάρκεια (Μήνες)")
    
    renewal_status = models.CharField(
        max_length=20, 
        choices=[
            ('PENDING', 'Μη ανανεωμένο'),
            ('DONE', 'Ανανεώθηκε'),
            ('THINKING', 'Το σκέφτεται'),
            ('CANCELLED', 'Δεν θα ανανεώσει'),
            ('NO_ANSWER', 'Δεν απάντησε'),
        ],
        default='PENDING',
        verbose_name="Κατάσταση Ανανέωσης"
    )

    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name="Υπάλληλος", editable=False)
    comments = models.TextField(verbose_name="Σχόλια / Σημειώσεις", blank=True, null=True)

    class Meta:
        verbose_name = "Συμβόλαιο"
        verbose_name_plural = "Συμβόλαια"
        ordering = ['-date']

    def __str__(self):
        return f"{self.full_name} - {self.type.name}"

@receiver(post_save, sender=User)
def set_default_permissions(sender, instance, created, **kwargs):
    if instance.is_staff and not instance.is_superuser:
        try:
            content_type = ContentType.objects.get_for_model(Contract)
            perms = Permission.objects.filter(content_type=content_type, codename__in=['add_contract', 'change_contract', 'view_contract', 'delete_contract'])
            instance.user_permissions.add(*perms)
        except Exception: pass