"""La asignación global de grupos y privilegios pertenece al superusuario técnico."""


class TechnicalSuperuserAdminMixin:
    def _technical_access(self, request):
        user = request.user
        return bool(user.is_active and user.is_staff and user.is_superuser)

    def has_module_permission(self, request):
        return self._technical_access(request) and super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return self._technical_access(request) and super().has_view_permission(request, obj)

    def has_add_permission(self, request):
        return self._technical_access(request) and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return self._technical_access(request) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self._technical_access(request) and super().has_delete_permission(request, obj)
