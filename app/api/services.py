from django.core.exceptions import ValidationError

def validate_transition(instance, field, new_value):
    model_name = instance.__class__.__name__
    if model_name == 'MissedPickup' and field == 'status' and isinstance(new_value, str):
        new_value = {'pending': 'Pending', 'resolved': 'Resolved'}.get(new_value.lower(), new_value)
    if model_name == 'Subscription' and field == 'active' and isinstance(new_value, str):
        new_value = new_value.lower()
    allowed = {
        ('MissedPickup', 'status'): {'pending': {'Resolved'}, 'Pending': {'Resolved'}, 'Resolved': set()},
        ('DustbinApplication', 'status'): {'Pending': {'Approved', 'Rejected'}, 'Approved': set(), 'Rejected': set()},
        ('Subscription', 'active'): {'active': {'ended'}, 'ended': {'active'}},
    }
    choices = dict(instance._meta.get_field(field).choices or [])
    if new_value not in choices:
        raise ValidationError({field: 'Select a valid status.'})
    current = getattr(instance, field)
    transitions = allowed.get((instance.__class__.__name__, field))
    current_key = current.lower() if isinstance(current, str) else current
    new_key = new_value.lower() if isinstance(new_value, str) else new_value
    if new_key == current_key:
        return new_value
    if transitions and new_value not in transitions.get(current, transitions.get(current_key, set())):
        raise ValidationError({field: f'Cannot change {current} to {new_value}.'})
    return new_value
