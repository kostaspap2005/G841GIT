from django.contrib import admin
from django import forms
from .models import Contract, ContractType
from django.contrib.auth.models import User, Group, Permission
from django.contrib.auth.admin import UserAdmin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Sum
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import path
from django.utils import timezone
from datetime import datetime, timedelta
from django.http import HttpResponse, HttpResponseRedirect
from django.core.exceptions import PermissionDenied
from django.utils.safestring import mark_safe
import openpyxl

# 1. Καθάρισμα Admin
try:
    admin.site.unregister(Group)
    admin.site.unregister(User)
except admin.sites.NotRegistered:
    pass

@admin.register(User)
class MyUserAdmin(UserAdmin):
    list_display = ('username', 'is_staff', 'is_superuser')
    
    # ΕΔΩ ΚΡΥΒΟΥΜΕ ΤΑ ΠΕΔΙΑ ΤΩΝ ΗΜΕΡΟΜΗΝΙΩΝ ΚΑΙ ΤΩΝ HASHES
    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Προσωπικά Στοιχεία', {'fields': ('first_name', 'last_name', 'email')}),
        ('Κατάσταση Χρήστη', {
            'fields': ('is_active', 'is_staff', 'is_superuser'),
        }),
    )

    def save_model(self, request, obj, form, change):
        # Πρώτα αποθηκεύουμε τον χρήστη
        super().save_model(request, obj, form, change)
        
        # Αν είναι Staff αλλά όχι Superuser, δίνουμε αυτόματα δικαιώματα
        if obj.is_staff and not obj.is_superuser:
            contract_ct = ContentType.objects.get_for_model(Contract)
            type_ct = ContentType.objects.get_for_model(ContractType)
            
            # Δικαιώματα για τα συμβόλαια + προβολή τύπων (view_contracttype)
            # ώστε να δουλεύει η φόρμα αλλά να μην εμφανίζονται στο μενού
            perms = Permission.objects.filter(
                content_type__in=[contract_ct, type_ct],
                codename__in=[
                    'add_contract', 'change_contract', 'view_contract', 'delete_contract',
                    'view_contracttype' 
                ]
            )
            obj.user_permissions.set(perms)

@admin.register(ContractType)
class ContractTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'has_retention', 'is_active')
    list_editable = ('has_retention', 'is_active')

    # ΑΥΤΟ ΕΙΝΑΙ ΤΟ ΚΛΕΙΔΙ:
    # Ελέγχει αν ο χρήστης επιτρέπεται να δει το μοντέλο στο μενού (Sidebar)
    def has_module_permission(self, request):
        # Επιστρέφει True μόνο αν είναι Superuser. 
        # Οι Staff θα παίρνουν False και η ενότητα θα κρύβεται τελείως.
        return request.user.is_superuser

    # Προληπτικά, απαγορεύουμε και την πρόσβαση μέσω απευθείας URL
    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

# 2. Φόρμα Συμβολαίου
class ContractForm(forms.ModelForm):
    class Meta:
        model = Contract
        fields = '__all__'
        exclude = ['renewal_status']

    def clean(self):
        cleaned_data = super().clean()
        contract_type_obj = cleaned_data.get("type")
        
        if contract_type_obj and contract_type_obj.has_retention:
            if not cleaned_data.get("afm"): 
                self.add_error('afm', "Το ΑΦΜ είναι υποχρεωτικό για συμβόλαια με ανανέωση!")
            if not cleaned_data.get("phone"):
                self.add_error('phone', "Το τηλέφωνο είναι υποχρεωτικό!")
            if not cleaned_data.get("duration_months"):
                self.add_error('duration_months', "Η διάρκεια είναι υποχρεωτική!")
        else:
            cleaned_data['afm'] = None
            cleaned_data['duration_months'] = None
            cleaned_data['program_name'] = ""
            cleaned_data['connection_type'] = 'NONE'

        return cleaned_data

@admin.register(Contract)
class ContractAdmin(admin.ModelAdmin):
    form = ContractForm
    
    # ΟΡΙΣΜΟΣ ΣΕΙΡΑΣ ΠΕΔΙΩΝ
    fields = (
        'date', 
        'type', 
        'connection_type', 
        'device_type',
        'program_name', 
        'full_name', 
        'afm', 
        'phone', 
        'points', 
        'duration_months', 
        'comments'
    )
    
    list_display = ('date', 'type', 'full_name', 'phone', 'points', 'user', 'status_alert')
    list_filter = ('user', 'type', 'date')
    search_fields = ('full_name', 'afm', 'phone', 'comments')
    change_list_template = "admin/contracts_changelist.html"

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        return qs.filter(user=request.user)

    def save_model(self, request, obj, form, change):
        # ΔΙΟΡΘΩΣΗ: Ορίζουμε τον χρήστη ΠΡΙΝ την αποθήκευση αν είναι νέο συμβόλαιο
        if not obj.pk:
            obj.user = request.user
        super().save_model(request, obj, form, change)

    def render_change_form(self, request, context, add=False, change=False, form_url='', obj=None):
        retention_ids = list(ContractType.objects.filter(has_retention=True).values_list('id', flat=True))
        all_types = {t.id: t.name.upper() for t in ContractType.objects.all()}
        
        js_code = f"""
            <script>
            document.addEventListener('DOMContentLoaded', function() {{
                const typeField = document.querySelector('#id_type');
                const connField = document.querySelector('#id_connection_type');
                const connRow = document.querySelector('.field-connection_type');
                const deviceRow = document.querySelector('.field-device_type');
                const retentionIds = {retention_ids};
                const typeNames = {all_types};
                
                const allConnOptions = Array.from(connField.options).map(opt => ({{
                    value: opt.value, text: opt.text
                }}));

                function toggleFields() {{
                    const selectedId = parseInt(typeField.value);
                    const selectedName = typeNames[selectedId] || "";
                    const isRetention = retentionIds.includes(selectedId);
                    const isRenew = selectedName.includes("RENEW");
                    
                    document.querySelectorAll('.field-afm, .field-duration_months, .field-program_name')
                            .forEach(row => {{ if(row) row.style.display = isRetention ? 'block' : 'none'; }});

                    if (connRow) {{
                        connRow.style.display = (isRetention && !isRenew) ? 'block' : 'none';
                    }}

                    if (deviceRow) {{
                        const isMobile = selectedName.includes("ΚΙΝΗΤΗ") || selectedName.includes("KINITI");
                        deviceRow.style.display = isMobile ? 'block' : 'none';
                    }}

                    if (connRow && connRow.style.display !== 'none') {{
                        let allowed = [];
                        if (selectedName === "ΣΤΑΘΕΡΗ" || selectedName === "ΚΙΝΗΤΗ") {{ 
                            allowed = ['NONE', 'NEW', 'PORT_IN', 'P2P']; 
                        }} else {{ 
                            allowed = ['NONE', 'NEW']; 
                        }}

                        connField.innerHTML = "";
                        allConnOptions.forEach(opt => {{
                            if (allowed.includes(opt.value)) {{ 
                                connField.add(new Option(opt.text, opt.value)); 
                            }}
                        }});
                    }} else if (connField) {{
                        connField.value = 'NONE';
                    }}
                }}

                if (typeField) {{
                    typeField.addEventListener('change', toggleFields);
                    toggleFields();
                }}
            }});
            </script>
        """
        response = super().render_change_form(request, context, add, change, form_url, obj)
        if hasattr(response, 'render') and callable(response.render):
            response.render() 
        if hasattr(response, 'content'):
            response.content = response.content.replace(b'</body>', js_code.encode() + b'</body>')
        return response

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "type":
            kwargs["queryset"] = ContractType.objects.filter(is_active=True)
            obj_id = request.resolver_match.kwargs.get('object_id')
            if obj_id:
                obj = self.get_object(request, obj_id)
                if obj:
                    import django.db.models as dj_models
                    kwargs["queryset"] = ContractType.objects.filter(
                        dj_models.Q(is_active=True) | dj_models.Q(id=obj.type.id)
                    )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def status_alert(self, obj):
        if not obj.duration_months: return "-"
        expiry = obj.date + timedelta(days=obj.duration_months * 30)
        today = timezone.now().date()
        remains = (expiry - today).days
        if remains < 0: return mark_safe(f'<b style="color:red;">ΕΛΗΞΕ ({abs(remains)} ημ.)</b>')
        elif remains <= 60: return mark_safe(f'<b style="color:orange;">ΛΗΓΕΙ ({remains} ημ.)</b>')
        return mark_safe('<b style="color:green;">ΕΝΕΡΓΟ</b>')
    status_alert.short_description = "Κατάσταση"

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context['custom_style'] = mark_safe("""
            <style>
                #header { background: #2c3e50 !important; }
                .button, input[type=submit] { background: #27ae60 !important; color: white !important; border-radius: 4px; }
                
                /* CSS Force Hide - Στοχεύουμε όλα τα πιθανά classes */
                .object-tools li:not(:first-child) { display: none !important; }
                .object-tools a[href*="dashboard"], 
                .object-tools a[href*="retention"], 
                .object-tools a[href*="export-excel"] { 
                    display: none !important; 
                }
            </style>
            <script>
                (function() {
                    var count = 0;
                    var interval = setInterval(function() {
                        // Ψάχνουμε όλα τα links μέσα στα εργαλεία
                        var tools = document.querySelectorAll('.object-tools li a');
                        tools.forEach(function(btn) {
                            var href = btn.getAttribute('href');
                            if (href && (href.includes('dashboard') || href.includes('retention') || href.includes('export-excel'))) {
                                btn.parentElement.remove(); // Διαγράφουμε τελείως το στοιχείο
                            }
                        });
                        count++;
                        if (count > 50) clearInterval(interval); // Σταματάμε μετά από 5 δευτερόλεπτα
                    }, 100);
                })();
            </script>
        """)
        return super().changelist_view(request, extra_context=extra_context)

    def get_urls(self):
        urls = super().get_urls()
        # Χρησιμοποιούμε wrap=False για να μην τα θεωρεί το Django ως "Admin Actions" 
        # που πρέπει να έχουν κουμπί
        custom_urls = [
            path('dashboard/', self.admin_site.admin_view(self.dashboard_view), name='contract-dashboard'),
            path('retention/', self.admin_site.admin_view(self.retention_view), name='contract-retention'),
            path('update-status/<int:pk>/<str:status>/', self.admin_site.admin_view(self.update_status_view), name='contract-update-status'),
            path('export-excel/', self.admin_site.admin_view(self.export_excel_view), name='export-excel'),
        ]
        return custom_urls + urls

    def update_status_view(self, request, pk, status):
        contract = get_object_or_404(Contract, pk=pk)
        contract.renewal_status = status
        contract.save()
        return redirect('admin:contract-retention')

    def retention_view(self, request):
        if not request.user.is_superuser: raise PermissionDenied
        today = timezone.now().date()
        selected_user_id = request.GET.get('user_id')
        selected_type_id = request.GET.get('type')
        qs = Contract.objects.filter(type__has_retention=True).exclude(renewal_status='DONE')
        if selected_user_id: qs = qs.filter(user_id=selected_user_id)
        if selected_type_id: qs = qs.filter(type_id=selected_type_id)
        ret_list = []
        for c in qs:
            if c.duration_months:
                exp = c.date + timedelta(days=c.duration_months * 30)
                diff = (exp - today).days
                if diff <= 60:
                    c.days_remaining = diff
                    c.abs_days_remaining = abs(diff)
                    c.exp_date = exp
                    ret_list.append(c)
        ret_list.sort(key=lambda x: x.days_remaining)
        context = {
            **self.admin_site.each_context(request),
            'contracts': ret_list,
            'title': 'Διαχείριση Ανανεώσεων',
            'contract_types': ContractType.objects.filter(has_retention=True),
            'all_users': User.objects.filter(is_staff=True),
        }
        return render(request, 'admin/contract_retention.html', context)

    def dashboard_view(self, request):
        if not request.user.is_staff: raise PermissionDenied
        today = timezone.now().date()
        start_date_str = request.GET.get('start_date')
        end_date_str = request.GET.get('end_date')
        selected_user_id = request.GET.get('user_id')

        if start_date_str and end_date_str:
            try:
                start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
                end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
            except:
                start_date = today.replace(day=1); end_date = today
        else:
            start_date = today.replace(day=1); end_date = today
            
        base_qs = Contract.objects.filter(date__range=[start_date, end_date])

        if request.user.is_superuser:
            all_users_stats = base_qs.values('user__id', 'user__username').annotate(total=Sum('points')).order_by('-total')
            if selected_user_id:
                filtered_qs = base_qs.filter(user_id=selected_user_id)
                try: selected_username = User.objects.get(id=selected_user_id).username
                except: selected_username = "Άγνωστος"
            else:
                filtered_qs = base_qs
                selected_username = "Γραφείο"
        else:
            all_users_stats = None
            filtered_qs = base_qs.filter(user=request.user)
            selected_username = request.user.username

        grand_total = filtered_qs.aggregate(Sum('points'))['points__sum'] or 0
        office_category_stats = filtered_qs.values('type__name').annotate(total=Sum('points')).order_by('-total')
        daily_stats = filtered_qs.values('date').annotate(total=Sum('points')).order_by('date')
        
        context = {
            **self.admin_site.each_context(request),
            'grand_total': grand_total, 
            'all_users_stats': list(all_users_stats) if all_users_stats else [],
            'office_category_stats': list(office_category_stats) if office_category_stats else [],
            'chart_labels': [s['date'].strftime('%d/%m') for s in daily_stats],
            'chart_data': [float(s['total']) for s in daily_stats],
            'selected_username': selected_username, 
            'start_date': start_date.strftime('%Y-%m-%d'), 
            'end_date': end_date.strftime('%Y-%m-%d'),
        }
        return render(request, 'admin/contract_dashboard.html', context)

    def export_excel_view(self, request):
        user_id = request.GET.get('user_id')
        start_date_str = request.GET.get('start_date')
        end_date_str = request.GET.get('end_date')
        qs = Contract.objects.all()
        if start_date_str and end_date_str: qs = qs.filter(date__range=[start_date_str, end_date_str])
            
        seller_name = "General"
        if user_id:
            qs = qs.filter(user_id=user_id)
            try: seller_name = User.objects.get(id=user_id).username
            except: seller_name = "Unknown"

        filename = f"Sales_{seller_name}_{start_date_str}_to_{end_date_str}.xlsx"
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Συμβόλαια"
        ws.append(['Ημερομηνία', 'Πωλητής', 'Τύπος Συμβολαίου', 'Τύπος Σύνδεσης', 'Είδος (SIMO/HANDSET)', 'Πρόγραμμα', 'Ονοματεπώνυμο Πελάτη', 'ΑΦΜ', 'Τηλέφωνο', 'Πόντοι', 'Διάρκεια (Μήνες)', 'Σχόλια'])
        for obj in qs:
            ws.append([obj.date.strftime('%d/%m/%Y'), obj.user.username if obj.user else "-", obj.type.name, obj.get_connection_type_display(), obj.get_device_type_display(), obj.program_name or "-", obj.full_name, obj.afm or "-", obj.phone or "-", obj.points, obj.duration_months or "-", obj.comments or "-"])

        for col in ws.columns:
            max_length = 0
            column = col[0].column_letter
            for cell in col:
                try:
                    if len(str(cell.value)) > max_length: max_length = len(str(cell.value))
                except: pass
            ws.column_dimensions[column].width = max_length + 2
            
        res = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        res['Content-Disposition'] = f'attachment; filename={filename}'
        wb.save(res); return res

admin.site.site_header = "Διαχείριση G841"

original_get_app_list = admin.AdminSite.get_app_list
def custom_get_app_list(self, request, app_label=None):
    app_list = original_get_app_list(self, request, app_label)
    if request.user.is_staff:
        dashboard_app = {
            'name': 'ΣΤΑΤΙΣΤΙΚΑ', 'app_label': 'dashboard_group', 'app_url': '/admin/contracts/contract/dashboard/', 'has_module_perms': True,
            'models': [{'name': '📊 DASHBOARD', 'object_name': 'dashboard', 'admin_url': '/admin/contracts/contract/dashboard/', 'view_only': True}]
        }
        app_list.append(dashboard_app)
        if request.user.is_superuser:
            retention_app = {
                'name': 'ΔΙΑΧΕΙΡΙΣΗ RETENTION', 'app_label': 'retention_group', 'app_url': '/admin/contracts/contract/retention/', 'has_module_perms': True,
                'models': [{'name': '⚠️ ΑΝΑΝΕΩΣΕΙΣ', 'object_name': 'retention', 'admin_url': '/admin/contracts/contract/retention/', 'view_only': True}]
            }
            app_list.append(retention_app)
    return app_list
admin.AdminSite.get_app_list = custom_get_app_list

# Αλλάζει τον τίτλο στην καρτέλα του Browser
admin.site.site_title = "G841"

# Αλλάζει το κείμενο στην κορυφή της σελίδας εισόδου (Login) και του Admin
admin.site.index_title = "Καλώς ήρθατε στο G841"

# Αυτό το έχεις ήδη, αλλά το βάζω για να είναι ολοκληρωμένο
admin.site.site_header = "Διαχείριση G841"