from django.urls import path
from .import *

from .views import receive_bin_status

urlpatterns = [
    path('bin-status/', receive_bin_status, name='device-bin-status'),
    path('receive_bin_status/', receive_bin_status, name='legacy-device-bin-status'),
]
