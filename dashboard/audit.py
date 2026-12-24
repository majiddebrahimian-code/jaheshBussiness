import json
import logging
from datetime import date, datetime

from .models import AuditLog


audit_logger = logging.getLogger("dashboard.audit")


def _serialize(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "name"):
        return value.name
    if hasattr(value, "pk"):
        return value.pk
    if isinstance(value, (list, tuple, set)):
        return [_serialize(item) for item in value]
    return value


def snapshot(instance):
    return {
        field.name: _serialize(getattr(instance, field.name))
        for field in instance._meta.concrete_fields
    }


def changed_fields(before, after):
    names = [name for name in after if before.get(name) != after.get(name)]
    return {
        "fields": names,
        "before": {name: before.get(name) for name in names},
        "after": {name: after.get(name) for name in names},
    }


def log_action(request, action, instance, changes=None):
    entry = AuditLog.objects.create(
        actor=request.user if request.user.is_authenticated else None,
        action=action,
        object_type=instance._meta.label,
        object_id=instance.pk,
        object_repr=str(instance)[:255],
        changes=changes or {},
        ip_address=request.META.get("REMOTE_ADDR"),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:255],
    )
    audit_logger.info(
        json.dumps(
            {
                "audit_log_id": entry.pk,
                "actor_id": entry.actor_id,
                "action": entry.action,
                "object_type": entry.object_type,
                "object_id": entry.object_id,
                "ip_address": entry.ip_address,
            },
            ensure_ascii=False,
        )
    )
    return entry
