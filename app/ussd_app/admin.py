from django.contrib import admin
from .models import *
# Register your models here.
admin.site.register(WastePickup)
admin.site.register(MissedPickup)
admin.site.register(Subscription)
admin.site.register(Feedback)
admin.site.register(Message)
admin.site.register(DustbinApplication)