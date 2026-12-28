"""Opt-in Web Push notifications (VAPID standard, RFC 8030/8291/8292).

Privacy: notification previews never contain private message content by
default. Delivery uses pywebpush when VAPID keys are configured via env
(ANVAYA_VAPID_PUBLIC_KEY / ANVAYA_VAPID_PRIVATE_KEY / ANVAYA_VAPID_SUBJECT);
without keys, notifications are recorded in history only and honestly
reported as not pushed. Nothing is faked.
"""
import hashlib, json, os, uuid
from urllib.parse import urlparse
from app.services import p0

CATEGORIES = ("messages", "reminders", "digest", "task_updates")
_DEFAULTS = {"messages": 1, "reminders": 1, "digest": 1, "task_updates": 1, "show_preview": 0}

def vapid():
    return (os.environ.get("ANVAYA_VAPID_PUBLIC_KEY") or "",
            os.environ.get("ANVAYA_VAPID_PRIVATE_KEY") or "",
            os.environ.get("ANVAYA_VAPID_SUBJECT") or "mailto:anvaya@example.com")

def configured():
    pub, priv, _ = vapid(); return bool(pub and priv)

def _prefs_row(c, member_id):
    r = c.execute("SELECT * FROM notification_prefs WHERE member_id=?", (member_id,)).fetchone()
    if not r: return dict(_DEFAULTS)
    return {k: r[k] for k in _DEFAULTS}

def get_prefs(member):
    c = p0.connect(); return {"preferences": _prefs_row(c, member["id"]),
                               "push_configured": configured(),
                               "vapid_public_key": vapid()[0] or None}

def set_prefs(member, values):
    c = p0.connect(); cur = _prefs_row(c, member["id"])
    for k in _DEFAULTS:
        if k in (values or {}): cur[k] = 1 if values[k] else 0
    c.execute("INSERT INTO notification_prefs(member_id,messages,reminders,digest,task_updates,show_preview,updated_at) VALUES(?,?,?,?,?,?,?) "
              "ON CONFLICT(member_id) DO UPDATE SET messages=excluded.messages,reminders=excluded.reminders,digest=excluded.digest,"
              "task_updates=excluded.task_updates,show_preview=excluded.show_preview,updated_at=excluded.updated_at",
              (member["id"], cur["messages"], cur["reminders"], cur["digest"], cur["task_updates"], cur["show_preview"], p0._iso()))
    c.commit(); return {"preferences": cur}

# Only real browser push services may receive server-initiated requests;
# a user-supplied endpoint must never turn the backend into an SSRF client.
_PUSH_HOSTS = ("fcm.googleapis.com", "web.push.apple.com")
_PUSH_SUFFIXES = (".push.services.mozilla.com", ".notify.windows.com",
                  ".push.apple.com")

def _endpoint_allowed(endpoint):
    try:
        u = urlparse(endpoint)
    except Exception:
        return False
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host or u.username or u.password:
        return False
    return host in _PUSH_HOSTS or host.endswith(_PUSH_SUFFIXES)

def subscribe(member, sub):
    endpoint = str((sub or {}).get("endpoint") or "")
    keys = (sub or {}).get("keys") or {}
    p256dh, auth = str(keys.get("p256dh") or ""), str(keys.get("auth") or "")
    if not _endpoint_allowed(endpoint) or len(endpoint) > 2048 or not p256dh or not auth:
        raise p0.P0Error(422, "Subscription not valid", "This browser could not create a secure notification subscription.")
    c = p0.connect(); h = hashlib.sha256(endpoint.encode()).hexdigest()
    c.execute("INSERT INTO push_subscriptions(id,member_id,family_id,endpoint,endpoint_hash,p256dh,auth,created_at,revoked_at) VALUES(?,?,?,?,?,?,?,?,NULL) "
              "ON CONFLICT(endpoint_hash) DO UPDATE SET member_id=excluded.member_id,family_id=excluded.family_id,p256dh=excluded.p256dh,auth=excluded.auth,revoked_at=NULL",
              (uuid.uuid4().hex, member["id"], member["family_id"], endpoint, h, p256dh, auth, p0._iso()))
    c.commit(); return {"subscribed": True, "push_configured": configured()}

def unsubscribe(member, endpoint=""):
    c = p0.connect()
    if endpoint:
        h = hashlib.sha256(str(endpoint).encode()).hexdigest()
        cur = c.execute("UPDATE push_subscriptions SET revoked_at=? WHERE member_id=? AND endpoint_hash=? AND revoked_at IS NULL",
                        (p0._iso(), member["id"], h))
    else:
        cur = c.execute("UPDATE push_subscriptions SET revoked_at=? WHERE member_id=? AND revoked_at IS NULL",
                        (p0._iso(), member["id"]))
    c.commit(); return {"unsubscribed": True, "revoked": cur.rowcount}

def _send_push(c, member_id, payload):
    """Returns (sent, failed). Revokes dead subscriptions (404/410)."""
    if not configured(): return 0, 0
    from pywebpush import webpush, WebPushException
    _, priv, subject = vapid(); sent = failed = 0
    subs = c.execute("SELECT * FROM push_subscriptions WHERE member_id=? AND revoked_at IS NULL", (member_id,)).fetchall()
    for s in subs:
        if not _endpoint_allowed(s["endpoint"]):
            failed += 1; continue
        try:
            webpush(subscription_info={"endpoint": s["endpoint"], "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}},
                    data=json.dumps(payload), vapid_private_key=priv, vapid_claims={"sub": subject}, ttl=86400)
            sent += 1
        except WebPushException as e:
            failed += 1
            code = getattr(getattr(e, "response", None), "status_code", None)
            if code in (404, 410):
                c.execute("UPDATE push_subscriptions SET revoked_at=?,last_error=? WHERE id=?", (p0._iso(), f"gone:{code}", s["id"]))
            else:
                c.execute("UPDATE push_subscriptions SET last_error=? WHERE id=?", (f"push:{code}", s["id"]))
        except Exception:
            failed += 1
    c.commit(); return sent, failed

def notify(recipient, category, title, body, url="/", dedupe_key=None):
    """Record + push one notification, respecting recipient preferences.
    recipient: member row/dict with id + family_id. Dedupe by dedupe_key."""
    if category not in CATEGORIES: category = "messages"
    c = p0.connect()
    if not _prefs_row(c, recipient["id"]).get(category, 1):
        return {"created": False, "reason": "preference_off"}
    nid = uuid.uuid4().hex
    cur = c.execute("INSERT OR IGNORE INTO notifications(id,family_id,recipient_id,category,title,body,url,dedupe_key,created_at,delivery_status) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (nid, recipient["family_id"], recipient["id"], category, title[:120], body[:240], url, dedupe_key, p0._iso(), "recorded"))
    c.commit()
    if cur.rowcount == 0: return {"created": False, "reason": "duplicate"}
    sent, failed = _send_push(c, recipient["id"], {"title": title, "body": body, "url": url, "tag": dedupe_key or nid})
    status = "pushed" if sent else ("push_failed" if failed else "recorded_no_push")
    c.execute("UPDATE notifications SET delivery_status=? WHERE id=?", (status, nid)); c.commit()
    return {"created": True, "id": nid, "pushed": sent, "failed": failed, "delivery_status": status}

def notify_message(sender, msg):
    """Direct: notify recipient only. Family Circle: notify every other
    family member. No private content by default; deduped per recipient."""
    c = p0.connect()
    kind = "voice message" if msg.get("kind") == "voice" else "message"
    if msg.get("scope") == "circle":
        rows = c.execute("SELECT * FROM members WHERE family_id=? AND id<>?",
                         (msg["family_id"], sender["id"])).fetchall()
        created = 0
        for r in rows:
            prefs = _prefs_row(c, r["id"])
            body = f"You have a new {kind} in your Family Circle."
            if prefs.get("show_preview") and msg.get("body"): body = msg["body"][:140]
            res = notify(r, "messages", f"Family Circle {kind} from {sender['name']}", body,
                         url="./#/home", dedupe_key=f"msg:{msg['id']}:{r['id']}")
            created += 1 if res.get("created") else 0
        return {"created": bool(created), "recipients": created}
    r = c.execute("SELECT * FROM members WHERE id=? AND family_id=?", (msg["recipient_id"], msg["family_id"])).fetchone()
    if not r or r["id"] == sender["id"]: return {"created": False, "reason": "no_recipient"}
    prefs = _prefs_row(c, r["id"])
    body = f"You have a new {kind} in Anvaya."
    if prefs.get("show_preview") and msg.get("body"): body = msg["body"][:140]
    return notify(r, "messages", f"New {kind} from {sender['name']}", body,
                  url="./#/home", dedupe_key=f"msg:{msg['id']}")

def history(member, limit=50):
    c = p0.connect()
    rows = c.execute("SELECT * FROM notifications WHERE recipient_id=? ORDER BY created_at DESC LIMIT ?",
                     (member["id"], max(1, min(int(limit or 50), 200)))).fetchall()
    unread = c.execute("SELECT COUNT(*) n FROM notifications WHERE recipient_id=? AND read_at IS NULL", (member["id"],)).fetchone()["n"]
    return {"notifications": [{"id": r["id"], "category": r["category"], "title": r["title"], "body": r["body"],
            "url": r["url"], "read": bool(r["read_at"]), "created_at": r["created_at"],
            "delivery_status": r["delivery_status"]} for r in rows], "unread": unread}

def mark_read(member, nid=None):
    c = p0.connect()
    if nid:
        cur = c.execute("UPDATE notifications SET read_at=? WHERE id=? AND recipient_id=? AND read_at IS NULL",
                        (p0._iso(), nid, member["id"]))
    else:
        cur = c.execute("UPDATE notifications SET read_at=? WHERE recipient_id=? AND read_at IS NULL",
                        (p0._iso(), member["id"]))
    c.commit(); return {"marked_read": cur.rowcount}
