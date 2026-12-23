import json
import logging
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import translation
from apps.notifications.models import Notification, PushSubscription
from apps.users.models import User

logger = logging.getLogger(__name__)


def send_web_push_to_user(user_id, payload):
    private_key = getattr(settings, "VAPID_PRIVATE_KEY", "")
    public_key = getattr(settings, "VAPID_PUBLIC_KEY", "")
    if not private_key or not public_key:
        return 0
    try:
        from pywebpush import webpush, WebPushException
    except ImportError:
        return 0

    claims = {"sub": getattr(settings, "VAPID_SUBJECT", "mailto:admin@upgrade.academy")}
    data = json.dumps(payload, ensure_ascii=False)
    sent = 0
    for sub in PushSubscription.objects.filter(user_id=user_id, is_active=True):
        try:
            webpush(
                subscription_info={
                    "endpoint": sub.endpoint,
                    "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
                },
                data=data,
                vapid_private_key=private_key,
                vapid_claims=claims,
                timeout=5,
            )
            sent += 1
        except WebPushException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code in (404, 410):
                sub.delete()
            else:
                logger.warning("WebPush failed for sub %s: %s", sub.pk, exc)
        except Exception as exc:
            logger.warning("WebPush error for sub %s: %s", sub.pk, exc)
    return sent


def notify_user(
    recipient,
    title,
    body,
    category=Notification.Category.SYSTEM,
    action_url="",
    deduplication_key=None,
    send_push=True,
):
    uid = recipient.pk if hasattr(recipient, "pk") else int(recipient)
    lang = translation.get_language() or getattr(settings, "LANGUAGE_CODE", "ru")
    with translation.override(lang):
        title_str = str(title)[:160]
        body_str = str(body)

    created = True
    if deduplication_key:
        try:
            notif, created = Notification.objects.get_or_create(
                recipient_id=uid,
                deduplication_key=deduplication_key,
                defaults={
                    "title": title_str,
                    "body": body_str,
                    "category": category,
                    "action_url": action_url,
                },
            )
        except IntegrityError:
            notif = Notification.objects.filter(
                recipient_id=uid, deduplication_key=deduplication_key
            ).first()
            created = False
    else:
        notif = Notification.objects.create(
            recipient_id=uid,
            title=title_str,
            body=body_str,
            category=category,
            action_url=action_url,
        )

    if created and send_push and notif:
        payload = {
            "id": notif.pk,
            "title": title_str,
            "body": body_str,
            "category": category,
            "url": action_url or "/",
        }
        transaction.on_commit(lambda: send_web_push_to_user(uid, payload))
    return notif, created


def notify_admins(
    title,
    body,
    category=Notification.Category.SYSTEM,
    action_url="",
    deduplication_prefix=None,
    send_push=True,
):
    admins = User.objects.filter(role__in=("admin", "superadmin"), is_active=True)
    results = []
    for admin_user in admins:
        dedup = (
            f"{deduplication_prefix}:{admin_user.pk}" if deduplication_prefix else None
        )
        results.append(
            notify_user(
                admin_user,
                title,
                body,
                category=category,
                action_url=action_url,
                deduplication_key=dedup,
                send_push=send_push,
            )
        )
    return results
