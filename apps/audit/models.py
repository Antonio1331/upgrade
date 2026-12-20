from django.db import models as m
from django.core.serializers.json import DjangoJSONEncoder


class AuditLog(m.Model):
    actor = m.ForeignKey("users.User", on_delete=m.PROTECT)
    created = m.DateTimeField(auto_now_add=True, db_index=True)
    action = m.CharField(max_length=50, db_index=True)
    target = m.CharField(max_length=100)
    old = m.JSONField(null=True, encoder=DjangoJSONEncoder)
    new = m.JSONField(null=True, encoder=DjangoJSONEncoder)
