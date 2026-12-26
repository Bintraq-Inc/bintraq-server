from rest_framework.permissions import BasePermission, SAFE_METHODS


def can_mark_messages_read(user):
    """Mirror StaffRolePermission for the message mark-read action, for /auth/me/."""
    return user.is_active and user.is_staff and (
        user.groups.filter(name__in=('operators', 'administrators')).exists()
        or user.has_perm('ussd_app.change_message')
    )


class StaffRolePermission(BasePermission):
    """Authenticated staff can read; writes require operator/admin role or Django perms."""
    message = 'Your account does not have permission to perform this action.'

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_staff:
            return False
        if request.method in SAFE_METHODS:
            return True
        if user.is_superuser:
            return True
        model = getattr(getattr(view, 'queryset', None), 'model', None)
        if model is None:
            return False
        action = getattr(view, 'action', None)
        if action == 'destroy' and user.groups.filter(name='administrators').exists():
            return True
        if action != 'destroy' and user.groups.filter(name='administrators').exists():
            return True
        if action != 'destroy' and user.groups.filter(name='operators').exists():
            return True
        if action != 'destroy' and model._meta.model_name == 'subscription' and user.groups.filter(name='cashiers').exists():
            return True
        permission_action = 'delete' if action == 'destroy' else 'add' if action == 'create' else 'change'
        return user.has_perm(f'{model._meta.app_label}.{permission_action}_{model._meta.model_name}')
