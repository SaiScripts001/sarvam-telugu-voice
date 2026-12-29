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

def notify(recipient, category, title, body, url="/", dedupe_key=None, sender_id=None, target_type=None, target_id=None, message_id=None, reply_to=None, scope=None, conversation_id=None):
    """Record + push one notification, respecting recipient preferences.
    recipient: member row/dict with id + family_id. Dedupe by dedupe_key."""
    if category not in CATEGORIES: category = "messages"
    c = p0.connect()
    if not _prefs_row(c, recipient["id"]).get(category, 1):
        return {"created": False, "reason": "preference_off"}
    nid = uuid.uuid4().hex
    cur = c.execute("INSERT OR IGNORE INTO notifications(id,family_id,recipient_id,category,title,body,url,dedupe_key,created_at,delivery_status,sender_id,target_type,target_id,message_id,reply_to,scope,conversation_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (nid, recipient["family_id"], recipient["id"], category, title[:120], body[:240], url, dedupe_key, p0._iso(), "recorded", sender_id, target_type, target_id, message_id, reply_to, scope, conversation_id))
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
                         url="./#/home", dedupe_key=f"msg:{msg['id']}:{r['id']}",
                         sender_id=sender["id"], target_type="message", target_id=msg["id"],
                         message_id=msg["id"], reply_to=msg.get("reply_to"), scope="circle",
                         conversation_id="circle")
            created += 1 if res.get("created") else 0
        return {"created": bool(created), "recipients": created}
    r = c.execute("SELECT * FROM members WHERE id=? AND family_id=?", (msg["recipient_id"], msg["family_id"])).fetchone()
    if not r or r["id"] == sender["id"]: return {"created": False, "reason": "no_recipient"}
    prefs = _prefs_row(c, r["id"])
    body = f"You have a new {kind} in Anvaya."
    if prefs.get("show_preview") and msg.get("body"): body = msg["body"][:140]
    title = (f"{sender['name']} replied with a {kind}" if msg.get("reply_to")
             else f"New {kind} from {sender['name']}")
    return notify(r, "messages", title, body,
                  url="./#/home", dedupe_key=f"msg:{msg['id']}",
                  sender_id=sender["id"], target_type="message", target_id=msg["id"],
                  message_id=msg["id"], reply_to=msg.get("reply_to"), scope="direct",
                  conversation_id=sender["id"])

def _ntype(r, msg=None):
    tt = r["target_type"] if "target_type" in r.keys() else None
    if tt == "message":
        if r["reply_to"]: return "reply"
        if r["scope"] == "circle": return "circle"
        return "voice" if (msg and msg["kind"] == "voice") else "message"
    if tt in ("event", "memory", "experience", "gallery", "anvi"): return tt
    return {"reminders": "event", "digest": "anvi", "task_updates": "anvi"}.get(r["category"], "message")

def history(member, limit=50):
    c = p0.connect()
    rows = c.execute("SELECT * FROM notifications WHERE recipient_id=? ORDER BY created_at DESC LIMIT ?",
                     (member["id"], max(1, min(int(limit or 50), 200)))).fetchall()
    unread = c.execute("SELECT COUNT(*) n FROM notifications WHERE recipient_id=? AND read_at IS NULL", (member["id"],)).fetchone()["n"]
    names = {r["id"]: r["name"] for r in c.execute("SELECT id,name FROM members WHERE family_id=?", (member["family_id"],))}
    prefs = _prefs_row(c, member["id"])
    out = []
    for r in rows:
        msg = None
        if r["message_id"]:
            msg = c.execute("SELECT * FROM messages WHERE id=? AND family_id=?", (r["message_id"], member["family_id"])).fetchone()
        item = {"id": r["id"], "category": r["category"], "type": _ntype(r, msg),
                "title": r["title"], "body": r["body"], "url": r["url"],
                "read": bool(r["read_at"]), "created_at": r["created_at"],
                "delivery_status": r["delivery_status"],
                "sender_id": r["sender_id"], "sender_name": names.get(r["sender_id"]),
                "target_type": r["target_type"], "target_id": r["target_id"],
                "message_id": r["message_id"], "reply_to": r["reply_to"],
                "scope": r["scope"], "conversation_id": r["conversation_id"]}
        if msg is not None:
            deleted = bool(msg["deleted_at"])
            item["message"] = {"kind": msg["kind"], "deleted": deleted,
                "duration_ms": msg["duration_ms"], "has_audio": bool(msg["audio_name"]) and not deleted,
                # Preview text only when recipient opted in (stored body already
                # honours that); transcript is content, same rule.
                "transcript": msg["transcript"] if (prefs.get("show_preview") and not deleted) else None,
                "preview_shown": bool(prefs.get("show_preview"))}
        out.append(item)
    return {"notifications": out, "unread": unread}

def resolve(member, nid):
    """Notification -> verified destination. Recipient-only (others 404,
    existence not revealed). Never marks notification or message read;
    deleted/unavailable targets return a graceful unavailable state and
    are never substituted with another item."""
    c = p0.connect()
    r = c.execute("SELECT * FROM notifications WHERE id=? AND recipient_id=?", (nid, member["id"])).fetchone()
    if not r: raise p0.P0Error(404, "Not found", "That notification was not found.")
    base = {"notification_id": r["id"], "type": _ntype(r), "available": False,
            "reason": "unavailable", "message": "This moment is no longer available.",
            "autoplay": False}
    tt, tid = r["target_type"], r["target_id"]
    if tt == "message" and r["message_id"]:
        try: row = p0.get_message(member, r["message_id"])
        except p0.P0Error: return base
        if row["deleted_at"]:
            return {**base, "reason": "deleted", "message": "This message was deleted by its sender."}
        scope = row["scope"] or "direct"
        other = None
        if scope == "direct":
            other = row["sender_id"] if row["recipient_id"] == member["id"] else row["recipient_id"]
        return {"notification_id": r["id"], "type": _ntype(r, row), "available": True,
                "destination": "conversation", "scope": scope, "conversation_id": other or "circle",
                "other_id": other, "message_id": row["id"], "reply_to": row["reply_to"],
                "sender_id": row["sender_id"], "kind": row["kind"],
                "duration_ms": row["duration_ms"], "has_audio": bool(row["audio_name"]),
                "transcript": row["transcript"], "autoplay": False}
    if tt == "event" and tid:
        from app.services import calendar as _cal
        try:
            _cal._init(c); ev = _cal._dict(c, member, _cal._get(c, member, tid))
        except Exception: return base
        return {"notification_id": r["id"], "type": "event", "available": True,
                "destination": "event", "target_id": tid, "event": ev, "autoplay": False}
    if tt == "experience" and tid:
        from app.services import experiences as _exp
        try: _c, row = _exp._get(member, tid)
        except Exception: return base
        return {"notification_id": r["id"], "type": "experience", "available": True,
                "destination": "experience", "target_id": tid,
                "experience": _exp._dict(_c, row), "autoplay": False}
    if tt == "memory" and tid:
        from app.services import family_ai as _fa
        try:
            row = _fa._mem_row(c, member, tid)
            if not _fa._can_view(c, member, row): return base
            mem = _fa._mem_dict(c, member, row)
        except Exception: return base
        return {"notification_id": r["id"], "type": "memory", "available": True,
                "destination": "memory", "target_id": tid, "memory": mem, "autoplay": False}
    if tt == "anvi":
        return {"notification_id": r["id"], "type": "anvi", "available": True,
                "destination": "anvi", "target_id": tid, "autoplay": False}
    return base

def mark_read(member, nid=None):
    c = p0.connect()
    if nid:
        cur = c.execute("UPDATE notifications SET read_at=? WHERE id=? AND recipient_id=? AND read_at IS NULL",
                        (p0._iso(), nid, member["id"]))
    else:
        cur = c.execute("UPDATE notifications SET read_at=? WHERE recipient_id=? AND read_at IS NULL",
                        (p0._iso(), member["id"]))
    c.commit(); return {"marked_read": cur.rowcount}
