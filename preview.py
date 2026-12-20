"""Isolated, in-memory demo. Never imports the production SQLite database."""

import os, json, sys, zlib, base64, secrets

os.environ.update(
    DJANGO_SETTINGS_MODULE="config.settings", DJANGO_SECRET_KEY=secrets.token_urlsafe()
)
from django.conf import settings

settings.DATABASES["default"]["NAME"] = ":memory:"
import django

django.setup()
from django.db import connection
from django.core.management import call_command
from django.core.serializers.json import DjangoJSONEncoder
from apps.views import dispatch, User, Certificate, certificate_pdf
from apps.demo import seed

payload = json.load(sys.stdin)
connection.ensure_connection()
conn = connection.connection
if payload.get("snapshot"):
    conn.deserialize(zlib.decompress(base64.b64decode(payload["snapshot"])))
else:
    call_command("migrate", verbosity=0, interactive=False)
    seed()
if payload.get("code"):
    cert = Certificate.objects.filter(code=payload["code"]).first()
    result = (
        {}
        if not cert
        else {"name": str(cert.student), "level": cert.level, "date": cert.issued}
    )
    if cert and payload.get("url"):
        result["pdf"] = base64.b64encode(certificate_pdf(cert, payload["url"])).decode()
else:
    actor = User.objects.filter(role=payload.get("role", "superadmin")).first()
    data = dispatch(actor, payload.get("form"))
    result = {"data": data}
    if not payload.get("snapshot") or payload.get("form"):
        result["snapshot"] = base64.b64encode(
            zlib.compress(conn.serialize(), 2)
        ).decode()
print(json.dumps(result, cls=DjangoJSONEncoder, ensure_ascii=False))
