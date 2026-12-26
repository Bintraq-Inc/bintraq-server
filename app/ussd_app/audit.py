import json

from django.forms.models import model_to_dict


def snapshot_instance(instance):
    return json.loads(json.dumps(model_to_dict(instance, exclude=('id',)), default=str))


def record_event(actor, instance, action, before=None, after=None, reason=''):
    from .models import AuditEvent
    safe_before = json.loads(json.dumps(before or {}, default=str))
    safe_after = json.loads(json.dumps(after if after is not None else snapshot_instance(instance), default=str))
    return AuditEvent.objects.create(
        actor=actor,
        model_label=instance._meta.label_lower,
        object_id=str(instance.pk),
        action=action,
        before=safe_before,
        after=safe_after,
        reason=str(reason or '')[:500],
    )
