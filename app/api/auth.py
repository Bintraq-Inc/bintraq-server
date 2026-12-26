from django.contrib.auth import authenticate, login, logout
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from django.middleware.csrf import get_token
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from .permissions import can_mark_messages_read
from .schema import CsrfTokenResponseSerializer, LoginResponseSerializer, MeResponseSerializer
from .serializers import PublicUserSerializer


class CsrfView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    @extend_schema(responses=CsrfTokenResponseSerializer, tags=['Authentication'])
    def get(self, request):
        return Response({'csrfToken': get_token(request)})


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'login'
    @extend_schema(request=LoginSerializer, responses=LoginResponseSerializer, tags=['Authentication'])
    @method_decorator(csrf_protect)
    def post(self, request):
        payload = LoginSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        user = authenticate(request, **payload.validated_data)
        if not user or not user.is_active or not user.is_staff:
            return Response({'detail': 'Invalid staff credentials.'}, status=status.HTTP_400_BAD_REQUEST)
        login(request, user)
        return Response({'user': PublicUserSerializer(user).data})


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]
    @extend_schema(request=None, responses={204: None}, tags=['Authentication'])
    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]
    @extend_schema(responses=MeResponseSerializer, tags=['Authentication'])
    def get(self, request):
        user = request.user
        groups = set(user.groups.values_list('name', flat=True))
        all_permissions = user.get_all_permissions()
        is_admin = user.is_superuser or 'administrators' in groups
        can_edit = is_admin or bool(groups & {'operators', 'cashiers'}) or any(permission.startswith(('ussd_app.change_', 'ussd_app.add_')) for permission in all_permissions)
        can_delete = is_admin or any(permission.startswith('ussd_app.delete_') for permission in all_permissions)
        permissions = []
        if can_edit:
            permissions.append('records.edit')
        if can_delete:
            permissions.append('records.delete')
        if user.is_staff:
            permissions.append('monitoring.view')
        if can_mark_messages_read(user):
            permissions.append('messages.mark_read')
        return Response({
            'username': user.username,
            'display_name': user.get_full_name() or user.username,
            'role': 'admin' if is_admin else 'cashier' if 'cashiers' in groups else 'operator' if can_edit else 'viewer',
            'permissions': permissions,
        })
