from django.contrib import admin
from .models import AgentExecution, AgentScheduleLease


@admin.register(AgentExecution)
class AgentExecutionAdmin(admin.ModelAdmin):
    list_display = ('account', 'status', 'started_at', 'finished_at')
    list_filter = ('status', 'account')
    readonly_fields = ('account', 'token', 'status', 'started_at', 'finished_at', 'report', 'error_message')
    ordering = ('-started_at',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(AgentScheduleLease)
class AgentScheduleLeaseAdmin(admin.ModelAdmin):
    list_display = ('account', 'expires_at', 'last_attempt_at')
    readonly_fields = ('account', 'token', 'expires_at', 'last_attempt_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
