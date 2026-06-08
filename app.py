import os
import json
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, session, url_for, make_response
from flask_socketio import SocketIO, emit, join_room, leave_room
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

try:
    from google import genai
except ImportError:
    genai = None

try:
    import requests
except Exception:
    requests = None


if load_dotenv:
    load_dotenv()

# Read Gemini API key from environment variable
GEMINI_API_KEY = os.getenv("AQ.Ab8RN6IE332dQzTXdyOMgn4pI62oe1-Jd_wox0aC6Gj4KKg9YQ", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
SECRET_KEY = os.getenv("MAKARNA_SECRET_KEY", "dev-secret-change-me")
ADMIN_REGISTRATION_CODE = os.getenv("MAKARNA_ADMIN_REGISTRATION_CODE", "")

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
USERS_FILE = DATA_DIR / "users.json"
UPLOAD_FOLDER = BASE_DIR / "static" / "uploads"
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

# Initialize or generate a persistent admin registration code.
# Priority order: environment variable -> data/admin_registration_code.txt -> generate new code
ADMIN_CODE_FILE = DATA_DIR / "admin_registration_code.txt"
if not ADMIN_REGISTRATION_CODE:
    try:
        if ADMIN_CODE_FILE.exists():
            ADMIN_REGISTRATION_CODE = ADMIN_CODE_FILE.read_text(encoding="utf-8").strip()
        else:
            import secrets, string

            code = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(8))
            ADMIN_REGISTRATION_CODE = code
            ADMIN_CODE_FILE.write_text(code, encoding="utf-8")
            print(f"Admin registration code generated: {code}")
    except Exception:
        # If reading/writing fails, fall back to environment variable (may be empty)
        pass

# Create or load a share token that can be used to expose the admin code
# via a URL (use with ngrok when you explicitly want to share the code).
ADMIN_SHARE_TOKEN = os.getenv("MAKARNA_ADMIN_SHARE_TOKEN", "")
ADMIN_SHARE_FILE = DATA_DIR / "admin_share_token.txt"
if not ADMIN_SHARE_TOKEN:
    try:
        if ADMIN_SHARE_FILE.exists():
            ADMIN_SHARE_TOKEN = ADMIN_SHARE_FILE.read_text(encoding="utf-8").strip()
        else:
            import secrets

            token = secrets.token_urlsafe(18)
            ADMIN_SHARE_TOKEN = token
            ADMIN_SHARE_FILE.write_text(token, encoding="utf-8")
            print(f"Admin share token generated: {token}")
    except Exception:
        pass


ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
CODE_EXTENSIONS = {"py","js","java","sh","bat","ps1","rb","php","c","cpp","h","go","rs","kt","swift"}
IMAGE_EXTENSIONS = {"png","jpg","jpeg","gif","webp","bmp","svg"}
VIDEO_EXTENSIONS = {"mp4","webm","mov","mkv","avi"}
AUDIO_EXTENSIONS = {"mp3","wav","ogg","m4a","flac"}

app = Flask(__name__)
app.config.update(
    SECRET_KEY=SECRET_KEY,
    UPLOAD_FOLDER=str(UPLOAD_FOLDER),
    MAX_CONTENT_LENGTH=MAX_UPLOAD_BYTES,
)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")


def detect_device(req):
    ua = (req.headers.get('User-Agent', '') or '').lower()
    tablet_keywords = ['ipad', 'tablet', 'kindle', 'silk', 'playbook']
    mobile_keywords = ['mobile', 'iphone', 'android', 'blackberry', 'windows phone', 'opera mini']
    for k in tablet_keywords:
        if k in ua:
            return 'tablet'
    for k in mobile_keywords:
        if k in ua:
            return 'mobile'
    if 'tablet' in ua:
        return 'tablet'
    return 'desktop'


@app.context_processor
def inject_device_type():
    try:
        return {'device_type': detect_device(request)}
    except Exception:
        return {'device_type': 'desktop'}


@app.route("/admin-code")
def admin_code():
    # Return the admin registration code only when the correct share token is provided
    token = request.args.get("share", "") or request.headers.get("X-Admin-Share", "")
    # Log request for debugging
    try:
        print(f"[admin_code] from={request.remote_addr} host={request.host} token={token}")
    except Exception:
        pass
    if not ADMIN_SHARE_TOKEN or token != ADMIN_SHARE_TOKEN:
        print(f"[admin_code] token mismatch (expected={ADMIN_SHARE_TOKEN})")
        return ("Not found", 404)
    print("[admin_code] token ok, returning code")
    return jsonify({"admin_registration_code": ADMIN_REGISTRATION_CODE})


@app.route("/admin-code/<share_token>")
def admin_code_path(share_token):
    # Path form: /admin-code/<token>
    try:
        print(f"[admin_code_path] from={request.remote_addr} host={request.host} token={share_token}")
    except Exception:
        pass
    if not ADMIN_SHARE_TOKEN or share_token != ADMIN_SHARE_TOKEN:
        print(f"[admin_code_path] token mismatch (expected={ADMIN_SHARE_TOKEN})")
        return ("Not found", 404)
    print("[admin_code_path] token ok, returning code")
    return jsonify({"admin_registration_code": ADMIN_REGISTRATION_CODE})


@app.route("/admin-invite/<share_token>")
def admin_invite_page(share_token):
    # Friendly HTML invite page for browser users
    try:
        print(f"[admin_invite_page] from={request.remote_addr} host={request.host} token={share_token}")
    except Exception:
        pass
    if not ADMIN_SHARE_TOKEN or share_token != ADMIN_SHARE_TOKEN:
        print(f"[admin_invite_page] token mismatch (expected={ADMIN_SHARE_TOKEN})")
        return ("Not found", 404)
    html = f"""<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><title>Admin Davet</title></head>
<body style="font-family:Helvetica,Arial,sans-serif;line-height:1.4;padding:20px;">
<h1>Admin daveti</h1>
<p>Admin kayıt kodu aşağıdadır. Bu kodla <a href="/makarna-admin">admin panel</a>'de kayıt olabilirsiniz.</p>
<pre style="font-size:1.2rem;padding:10px;background:#f5f5f5;border-radius:6px;">{ADMIN_REGISTRATION_CODE}</pre>
<p>Kodu kopyalayın ve admin kayıt formundaki <strong>Admin kayıt kodu</strong> alanına yapıştırın.</p>
</body></html>"""
    return html

bot_aktif = True
rooms = {}
sid_index = {}
user_sid_map = {}
admin_messages = []

# Persistence files for runtime state
ROOMS_FILE = DATA_DIR / "rooms.json"
ADMIN_MESSAGES_FILE = DATA_DIR / "admin_messages.json"


def load_state():
    global rooms, admin_messages
    try:
        if ROOMS_FILE.exists():
            with ROOMS_FILE.open("r", encoding="utf-8") as f:
                rooms = json.load(f)
        if ADMIN_MESSAGES_FILE.exists():
            with ADMIN_MESSAGES_FILE.open("r", encoding="utf-8") as f:
                admin_messages = json.load(f)
    except Exception:
        rooms = {}
        admin_messages = []
    # ensure sid structures start empty
    global sid_index, user_sid_map
    sid_index = {}
    user_sid_map = {}


def save_state():
    try:
        with ROOMS_FILE.open("w", encoding="utf-8") as f:
            json.dump(rooms, f, ensure_ascii=False, indent=2)
        with ADMIN_MESSAGES_FILE.open("w", encoding="utf-8") as f:
            json.dump(admin_messages, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# Load persisted state if available
load_state()


def load_auth_store():
    if not USERS_FILE.exists():
        return {"users": {}, "admins": {}}
    with USERS_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_auth_store(store):
    with USERS_FILE.open("w", encoding="utf-8") as file:
        json.dump(store, file, ensure_ascii=False, indent=2)


def create_account(kind, username, password):
    username = username.strip()
    if not username or len(username) < 3:
        return False, "Kullanıcı adı en az 3 karakter olmalı."
    # Anti-Gmail protection: reject usernames that are Gmail addresses
    try:
        if '@' in username:
            domain = username.split('@', 1)[1].lower()
            if domain in ("gmail.com", "googlemail.com") or domain.endswith('.gmail.com'):
                return False, "Gmail adresleri kabul edilmiyor. Lütfen farklı bir e-posta/digest kullanın."
    except Exception:
        pass
    if len(password) < 6:
        return False, "Şifre en az 6 karakter olmalı."

    store = load_auth_store()
    bucket = store[kind]
    if username in bucket:
        return False, "Bu kullanıcı adı zaten kayıtlı."

    bucket[username] = {
        "password_hash": generate_password_hash(password),
        "created_at": now_iso(),
        "banned": False,
        "ban_reason": None,
        "banned_until": None,
    }
    save_auth_store(store)
    return True, None


def verify_account(kind, username, password):
    store = load_auth_store()
    account = store.get(kind, {}).get(username)
    if not account:
        return False
    # Handle temporary bans expiry
    if account.get("banned"):
        bu = account.get("banned_until")
        if bu:
            try:
                until = datetime.fromisoformat(bu)
                if datetime.now(timezone.utc) > until:
                    account["banned"] = False
                    account["banned_until"] = None
                    account["ban_reason"] = None
                    save_auth_store(store)
                else:
                    return False
            except Exception:
                return False
        else:
            return False
    return check_password_hash(account["password_hash"], password)


def generate_remember_token(kind, username, days=30):
    import secrets
    store = load_auth_store()
    bucket = store.get(kind, {})
    acct = bucket.get(username)
    if not acct:
        return None
    token = secrets.token_urlsafe(32)
    acct['remember_token'] = token
    try:
        until = datetime.now(timezone.utc) + timedelta(days=days)
        acct['remember_until'] = until.isoformat()
    except Exception:
        acct['remember_until'] = None
    save_auth_store(store)
    return token


def clear_remember_token(kind, username):
    store = load_auth_store()
    acct = store.get(kind, {}).get(username)
    if not acct:
        return
    acct.pop('remember_token', None)
    acct.pop('remember_until', None)
    save_auth_store(store)


def get_account(kind, username):
    store = load_auth_store()
    return store.get(kind, {}).get(username)


def format_ban_until(until_iso):
    """Return a human-friendly Turkish string for remaining ban time.
    Examples: '1 dakika', '2 saat', '3 gün', or None if parsing fails.
    """
    if not until_iso:
        return None
    # Normalize common ISO variations (e.g. trailing 'Z') to something
    # parseable by datetime.fromisoformat
    s = str(until_iso).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        until = datetime.fromisoformat(s)
    except Exception:
        # Fallback: try parsing without timezone then assume UTC
        try:
            until = datetime.fromisoformat(s)
        except Exception:
            return None
    now = datetime.now(timezone.utc)
    # If until has no tzinfo, assume UTC
    if until.tzinfo is None:
        until = until.replace(tzinfo=timezone.utc)
    delta = until - now
    total_seconds = int(delta.total_seconds())
    if total_seconds <= 0:
        return "Yasaklama süresi sona erdi"
    minutes = (total_seconds + 59) // 60
    if minutes < 60:
        # show singular/plural in a natural way
        return f"{minutes} dakika"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} saat"
    days = hours // 24
    return f"{days} gün"


def admin_setup_required():
    return not load_auth_store().get("admins")


# Ensure a default admin exists for quick local access (per project spec)
def ensure_default_admin():
    store = load_auth_store()
    admins = store.get("admins", {})
    if not admins:
        # create a default admin account: admin / makarna123
        create_account("admins", "admin", "makarna123")
    else:
        # ensure ban fields on existing accounts
        changed = False
        for k, v in admins.items():
            if 'banned' not in v:
                v.setdefault('banned', False)
                v.setdefault('ban_reason', None)
                v.setdefault('banned_until', None)
                changed = True
        if changed:
            save_auth_store(store)


# create default admin on startup if none exist
ensure_default_admin()


def can_register_admin(registration_code):
    # Always require a valid registration code for admin creation.
    # The code is loaded from an environment variable or the persistent file created at startup.
    return bool(ADMIN_REGISTRATION_CODE) and registration_code == ADMIN_REGISTRATION_CODE


def now_iso():
    return datetime.now(timezone.utc).isoformat()


# --- i18n / translations ---
TRANSLATIONS = {}


def load_translations():
    global TRANSLATIONS
    TRANSLATIONS = {}
    lang_dir = DATA_DIR / "lang"
    try:
        if not lang_dir.exists():
            lang_dir.mkdir(parents=True, exist_ok=True)
        for p in lang_dir.glob("*.json"):
            try:
                with p.open("r", encoding="utf-8") as f:
                    TRANSLATIONS[p.stem] = json.load(f)
            except Exception:
                TRANSLATIONS[p.stem] = {}
    except Exception:
        TRANSLATIONS = {}


def t_get(lang, key, **kwargs):
    # ensure translations loaded
    if not TRANSLATIONS:
        load_translations()
    # fallback chain: requested lang -> 'tr' -> 'en' -> key
    d = TRANSLATIONS.get(lang, {})
    val = d.get(key)
    if val is None:
        val = TRANSLATIONS.get('tr', {}).get(key)
    if val is None:
        val = TRANSLATIONS.get('en', {}).get(key)
    if val is None:
        val = key
    try:
        return val.format(**kwargs)
    except Exception:
        return val


@app.context_processor
def inject_i18n_helpers():
    def _t(key, **kwargs):
        # determine language: cookie > Accept-Language (simple) > 'tr'
        lang = request.cookies.get('lang') if request else None
        if not lang:
            al = request.headers.get('Accept-Language', '') if request else ''
            lang = (al.split(',')[0].split('-')[0] if al else 'tr')
        return t_get(lang, key, **kwargs)

    lang = request.cookies.get('lang') if request else 'tr'
    return {'_t': _t, 'current_language': lang}


# Language switching via UI has been removed; keep server-side i18n helpers.


# load translations on startup
load_translations()


@app.route('/_debug_translations')
def _debug_translations():
    try:
        return jsonify(TRANSLATIONS)
    except Exception:
        return jsonify({})
# Language switching endpoint removed — UI is language-selector-free now.


def get_user_id():
    if "user_id" not in session:
        session["user_id"] = uuid.uuid4().hex[:12]
    return session["user_id"]


def is_user_logged_in():
    return bool(session.get("user_ok"))


def is_admin_logged_in():
    return bool(session.get("admin_ok"))


def public_room_snapshot():
    return [
        {
            "room_id": room_id,
            "user_id": data["user_id"],
            "username": data.get("username", "user"),
            "created_at": data["created_at"],
            "message_count": len(data["history"]),
        }
        for room_id, data in sorted(rooms.items(), key=lambda item: item[1]["created_at"])
    ]


def ensure_room(room_id, user_id, username="user"):
    if room_id not in rooms:
        rooms[room_id] = {
            "room_id": room_id,
            "user_id": user_id,
            "username": username,
            "display_name": f"Oda {room_id}",
            "ai_name": "Makarna AI",
            "created_at": now_iso(),
            "history": [],
        }
        socketio.emit(
            "admin_notice",
            {
                "type": "new_room",
                "room_id": room_id,
                "user_id": user_id,
                "username": username,
                "text": f"Kullanıcı yeni bir destek odası başlattı (Oda ID: {room_id})",
                "created_at": now_iso(),
            },
            room="admins",
        )
        socketio.emit("rooms_snapshot", public_room_snapshot(), room="admins")
        # persist
        save_state()
    return rooms[room_id]


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() not in set()


def append_message(room_id, message):
    if room_id in rooms:
        rooms[room_id]["history"].append(message)
        # persist messages
        save_state()


@app.route('/api/preview')
def api_preview():
    if requests is None:
        return jsonify({'error': 'Preview unavailable (requests missing)'}), 500
    url = request.args.get('url', '').strip()
    if not url:
        return jsonify({'error': 'Missing url'}), 400
    # Basic safety: only allow http/https
    if not (url.startswith('http://') or url.startswith('https://')):
        return jsonify({'error': 'Invalid url scheme'}), 400
    try:
        resp = requests.get(url, timeout=3, headers={'User-Agent': 'MakarnaAI/1.0 (+https://example/)'} )
        txt = resp.text
    except Exception as e:
        return jsonify({'error': 'Failed to fetch url'}), 502
    # crude extraction of OpenGraph / meta tags
    def find_meta(prop_names):
        import re
        for name in prop_names:
            # og:property
            m = re.search(r'<meta[^>]+property=["\']%s["\'][^>]+content=["\']([^"\']+)["\']' % re.escape(name), txt, re.I)
            if m:
                return m.group(1)
            # name= fallback
            m = re.search(r'<meta[^>]+name=["\']%s["\'][^>]+content=["\']([^"\']+)["\']' % re.escape(name), txt, re.I)
            if m:
                return m.group(1)
        return None

    title = find_meta(['og:title', 'twitter:title', 'title'])
    description = find_meta(['og:description', 'twitter:description', 'description'])
    image = find_meta(['og:image', 'twitter:image'])
    # Fallback: try <title>
    if not title:
        import re
        m = re.search(r'<title>([^<]+)</title>', txt, re.I)
        if m:
            title = m.group(1).strip()

    return jsonify({'url': url, 'title': title, 'description': description, 'image': image})


def ban_user_by_username(username, reason=None, minutes=None):
    store = load_auth_store()
    if username in store.get('users', {}):
        user = store['users'][username]
    elif username in store.get('admins', {}):
        user = store['admins'][username]
    else:
        return False
    user['banned'] = True
    user['ban_reason'] = reason
    if minutes:
        try:
            mins = int(minutes)
            until = datetime.now(timezone.utc) + timedelta(minutes=mins)
            user['banned_until'] = until.isoformat()
        except Exception:
            user['banned_until'] = None
    else:
        user['banned_until'] = None
    save_auth_store(store)
    return True


def unban_user_by_username(username):
    """Remove ban flags for a given username in users or admins store."""
    store = load_auth_store()
    if username in store.get('users', {}):
        user = store['users'][username]
    elif username in store.get('admins', {}):
        user = store['admins'][username]
    else:
        return False
    user['banned'] = False
    user['ban_reason'] = None
    user['banned_until'] = None
    save_auth_store(store)
    return True


def warn_user_by_username(username, reason=None):
    store = load_auth_store()
    acct = store.get('users', {}).get(username) or store.get('admins', {}).get(username)
    if not acct:
        return False
    acct.setdefault('warnings', []).append({'reason': reason, 'created_at': now_iso()})
    save_auth_store(store)
    return True


def mute_user_by_username(username, minutes=None):
    store = load_auth_store()
    acct = store.get('users', {}).get(username) or store.get('admins', {}).get(username)
    if not acct:
        return False
    acct['muted'] = True
    if minutes:
        try:
            mins = int(minutes)
            until = datetime.now(timezone.utc) + timedelta(minutes=mins)
            acct['muted_until'] = until.isoformat()
        except Exception:
            acct['muted_until'] = None
    else:
        acct['muted_until'] = None
    save_auth_store(store)
    return True


def unmute_user_by_username(username):
    store = load_auth_store()
    acct = store.get('users', {}).get(username) or store.get('admins', {}).get(username)
    if not acct:
        return False
    acct['muted'] = False
    acct['muted_until'] = None
    save_auth_store(store)
    return True


def promote_user_to_admin(username):
    store = load_auth_store()
    users = store.get('users', {})
    admins = store.get('admins', {})
    if username not in users:
        return False
    acct = users.pop(username)
    # ensure admin fields
    acct.setdefault('banned', False)
    acct.setdefault('ban_reason', None)
    acct.setdefault('banned_until', None)
    admins[username] = acct
    save_auth_store(store)
    return True


def demote_admin_to_user(username):
    store = load_auth_store()
    users = store.get('users', {})
    admins = store.get('admins', {})
    if username not in admins:
        return False
    acct = admins.pop(username)
    acct.setdefault('banned', False)
    acct.setdefault('ban_reason', None)
    acct.setdefault('banned_until', None)
    users[username] = acct
    save_auth_store(store)
    return True


def list_bans():
    store = load_auth_store()
    out = []
    for scope in ('users', 'admins'):
        for uname, acct in store.get(scope, {}).items():
            if acct.get('banned'):
                out.append({'username': uname, 'reason': acct.get('ban_reason'), 'banned_until': acct.get('banned_until'), 'scope': scope})
    return out


def list_users():
    store = load_auth_store()
    out = []
    for scope in ('users', 'admins'):
        for uname, acct in store.get(scope, {}).items():
            out.append({'username': uname, 'created_at': acct.get('created_at'), 'banned': acct.get('banned', False), 'scope': scope})
    return out


def force_logout_username(username):
    # clear remember tokens for username and attempt to disconnect any sockets if possible
    store = load_auth_store()
    acct = store.get('users', {}).get(username) or store.get('admins', {}).get(username)
    if not acct:
        return False
    acct.pop('remember_token', None)
    acct.pop('remember_until', None)
    save_auth_store(store)
    return True


def regenerate_admin_registration_code():
    import secrets
    global ADMIN_REGISTRATION_CODE
    token = secrets.token_urlsafe(12)
    ADMIN_REGISTRATION_CODE = token
    try:
        ADMIN_CODE_FILE.write_text(token, encoding='utf-8')
    except Exception:
        pass
    return token


def regenerate_admin_share_token():
    import secrets
    global ADMIN_SHARE_TOKEN
    token = secrets.token_urlsafe(12)
    ADMIN_SHARE_TOKEN = token
    try:
        ADMIN_SHARE_FILE.write_text(token, encoding='utf-8')
    except Exception:
        pass
    return token


def kick_user_by_user_id(user_id, reason=None):
    # Find sids for this user and disconnect them
    sids = list(user_sid_map.get(user_id, set()))
    for sid in sids:
        try:
            socketio.emit('kicked', {'reason': reason or 'Kicked by admin.'}, room=sid)
            socketio.disconnect(sid)
        except Exception:
            pass



@socketio.on("close_room")
def close_room(data):
    room_id = str(data.get("room_id", "")).strip()
    if not room_id or room_id not in rooms:
        return
    # Only admins may close rooms
    if not is_admin_logged_in():
        emit("admin_error", {"error": "Bu oda kapatma yetkiniz yok. Sadece adminler kapatabilir."})
        return
    # Notify room and admins, then remove
    socketio.emit("room_closed", {"room_id": room_id}, room=room_id)
    notice = {
        "type": "room_closed",
        "room_id": room_id,
        "text": f"Oda kapatıldı (Oda ID: {room_id})",
        "created_at": now_iso(),
    }
    socketio.emit("admin_notice", notice, room="admins")
    rooms.pop(room_id, None)
    save_state()
    socketio.emit("rooms_snapshot", public_room_snapshot(), room="admins")


@socketio.on("set_room_properties")
def set_room_properties(data):
    room_id = str(data.get("room_id", "")).strip()
    if not room_id or room_id not in rooms:
        return
    # Only admins may change room properties
    if not is_admin_logged_in():
        emit("admin_error", {"error": "Bu oda üzerinde değişiklik yapma yetkiniz yok. Sadece adminler düzenleyebilir."})
        return
    name = data.get("display_name")
    ai_name = data.get("ai_name")
    if name is not None:
        rooms[room_id]["display_name"] = str(name)[:120]
    if ai_name is not None:
        rooms[room_id]["ai_name"] = str(ai_name)[:60]
    save_state()
    # inform room and admins
    socketio.emit("room_updated", {"room_id": room_id, "display_name": rooms[room_id]["display_name"], "ai_name": rooms[room_id]["ai_name"]}, room=room_id)
    socketio.emit("rooms_snapshot", public_room_snapshot(), room="admins")


def ai_answer(room_id):
    history = rooms.get(room_id, {}).get("history", [])
    prompt_lines = [
        "Sen Makarna AI adlı şeffaf, yardımsever bir müşteri destek asistanısın.",
        "Kısa, net ve Türkçe cevap ver. Gizlilik ve açık rıza konularında dikkatli ol.",
        "",
        "Konuşma geçmişi:",
    ]
    for item in history[-20:]:
        if item.get("kind") != "text":
            continue
        role = "Asistan" if item.get("sender") in {"ai", "moderator"} else "Kullanıcı"
        prompt_lines.append(f"{role}: {item.get('text', '')}")

    if genai and GEMINI_API_KEY:
        client = genai.Client(api_key=GEMINI_API_KEY)
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents="\n".join(prompt_lines),
        )
        return response.text.strip()

    return "Gemini API anahtarı yapılandırılmadı. Otomatik yanıtlar için GEMINI_API_KEY ortam değişkenini tanımlayın."


def render_logout_page(target="/"):
    return f"""<!doctype html>
<html lang="tr">
<head><meta charset="utf-8"><title>Çıkış</title></head>
<body>
<script>
localStorage.removeItem("makarna_ai_state_v1");
localStorage.removeItem("makarna_ai_user_id");
localStorage.removeItem("makarna_ai_consent");
localStorage.removeItem("makarna_ai_login");
window.location.replace("{target}");
</script>
</body>
</html>"""


@app.route("/")
def index():
    # Choose appropriate template based on detected device type
    tpl = 'index.html'
    dev = detect_device(request)
    # prefer device-specific templates only if they exist
    if dev == 'mobile' and (BASE_DIR / 'templates' / 'index_mobile.html').exists():
        tpl = 'index_mobile.html'
    elif dev == 'tablet' and (BASE_DIR / 'templates' / 'index_tablet.html').exists():
        tpl = 'index_tablet.html'
    if not is_user_logged_in():
        return render_template(tpl, authenticated=False, username=None, user_id=None, error=None, register_error=None)
    # If logged in, ensure account is not banned; show ban page if so
    uname = session.get('username')
    acct = get_account('users', uname) if uname else None
    if acct and acct.get('banned'):
        reason = acct.get('ban_reason')
        until = acct.get('banned_until')
        until_display = format_ban_until(until)
        return render_template('ban.html', reason=reason, until_display=until_display, until_raw=until)
    return render_template(
        tpl,
        authenticated=True,
        username=session.get("username", "user"),
        user_id=get_user_id(),
        error=None,
    )


@app.route("/login", methods=["POST"])
def login():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    # If the account exists but is banned, show ban page with details
    acct = get_account('users', username)
    if acct and acct.get('banned'):
        reason = acct.get('ban_reason')
        until = acct.get('banned_until')
        until_display = format_ban_until(until)
        return render_template('ban.html', reason=reason, until_display=until_display, until_raw=until)

    if verify_account("users", username, password):
        session.clear()
        session["user_ok"] = True
        session["username"] = username
        session["user_id"] = uuid.uuid4().hex[:12]
        # remember-me support
        remember = request.form.get('remember') == 'on'
        resp = redirect(url_for("index"))
        if remember:
            token = generate_remember_token('users', username)
            if token:
                resp.set_cookie('makarna_rem_user', token, max_age=30*24*3600, httponly=True, samesite='Lax')
        return resp

    return render_template(
        "index.html",
        authenticated=False,
        username=None,
        user_id=None,
        error="Geçersiz kullanıcı adı veya şifre.",
        register_error=None,
    )


@app.route("/register", methods=["POST"])
def register():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    ok, error = create_account("users", username, password)
    if not ok:
        return render_template("index.html", authenticated=False, username=None, user_id=None, error=None, register_error=error)
    session.clear()
    session["user_ok"] = True
    session["username"] = username
    session["user_id"] = uuid.uuid4().hex[:12]
    # handle remember-me
    remember = request.form.get('remember') == 'on'
    resp = redirect(url_for("index"))
    if remember:
        token = generate_remember_token('users', username)
        if token:
            resp.set_cookie('makarna_rem_user', token, max_age=30*24*3600, httponly=True, samesite='Lax')
    return resp


@app.route("/logout")
def logout():
    # clear server-side remember token if present
    try:
        uname = session.get('username')
        if uname:
            clear_remember_token('users', uname)
    except Exception:
        pass
    session.clear()
    resp = make_response(render_logout_page("/"))
    resp.set_cookie('makarna_rem_user', '', expires=0)
    resp.set_cookie('makarna_rem_admin', '', expires=0)
    return resp


@app.route("/makarna-admin", methods=["GET", "POST"])
def admin():
    if request.method == "POST":
        mode = request.form.get("mode", "login")
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        registration_code = request.form.get("registration_code", "").strip()

        if mode in {"setup", "register"}:
            if not can_register_admin(registration_code):
                return render_template(
                    "admin.html",
                    authorized=False,
                    setup_required=admin_setup_required(),
                    error=None,
                    register_error="Admin kaydı için geçerli kayıt kodu gerekir.",
                )
            ok, error = create_account("admins", username, password)
            if not ok:
                return render_template(
                    "admin.html",
                    authorized=False,
                    setup_required=admin_setup_required(),
                    error=None,
                    register_error=error,
                )
            session.clear()
            session["admin_ok"] = True
            session["admin_username"] = username
            # handle remember-me for admin
            remember = request.form.get('remember') == 'on'
            resp = redirect(url_for("admin"))
            if remember:
                token = generate_remember_token('admins', username)
                if token:
                    resp.set_cookie('makarna_rem_admin', token, max_age=30*24*3600, httponly=True, samesite='Lax')
            return resp

        if verify_account("admins", username, password):
            session.clear()
            session["admin_ok"] = True
            session["admin_username"] = username
            remember = request.form.get('remember') == 'on'
            resp = redirect(url_for("admin"))
            if remember:
                token = generate_remember_token('admins', username)
                if token:
                    resp.set_cookie('makarna_rem_admin', token, max_age=30*24*3600, httponly=True, samesite='Lax')
            return resp
        return render_template(
            "admin.html",
            authorized=False,
            setup_required=admin_setup_required(),
            error="Geçersiz admin kullanıcı adı veya şifre.",
            register_error=None,
        )

    # choose admin template variant if available
    admin_tpl = 'admin.html'
    dev = detect_device(request)
    if dev == 'mobile' and (BASE_DIR / 'templates' / 'admin_mobile.html').exists():
        admin_tpl = 'admin_mobile.html'
    elif dev == 'tablet' and (BASE_DIR / 'templates' / 'admin_tablet.html').exists():
        admin_tpl = 'admin_tablet.html'

    if not is_admin_logged_in():
        return render_template(
            admin_tpl,
            authorized=False,
            setup_required=admin_setup_required(),
            error=None,
            register_error=None,
        )
    return render_template(admin_tpl, authorized=True, admin_username=session.get("admin_username", "admin"))


@app.route("/admin-logout")
def admin_logout():
    try:
        uname = session.get('admin_username')
        if uname:
            clear_remember_token('admins', uname)
    except Exception:
        pass
    session.clear()
    resp = make_response(render_logout_page("/makarna-admin"))
    resp.set_cookie('makarna_rem_admin', '', expires=0)
    resp.set_cookie('makarna_rem_user', '', expires=0)
    return resp


@app.route("/api/session")
def api_session():
    return jsonify(
        {
            "user_authenticated": is_user_logged_in(),
            "admin_authenticated": is_admin_logged_in(),
            "username": session.get("username"),
            "user_id": session.get("user_id"),
        }
    )


@app.route("/api/upload", methods=["POST"])
def upload_file():
    consent = request.form.get("consent") == "true"
    room_id = request.form.get("room_id", "").strip()
    sender = request.form.get("sender", "user").strip()

    if not consent:
        return jsonify({"error": "Dosya yüklemek için açık rıza gerekir."}), 403
    if sender == "moderator":
        if not is_admin_logged_in():
            return jsonify({"error": "Yetkisiz moderatör yüklemesi."}), 401
        user_id = request.form.get("user_id", "moderator").strip()
        username = "moderator"
    else:
        if not is_user_logged_in():
            return jsonify({"error": "Kullanıcı girişi gerekli."}), 401
        user_id = get_user_id()
        username = session.get("username", "user")

    if "file" not in request.files:
        return jsonify({"error": "Dosya bulunamadı."}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "Dosya adı boş."}), 400

    safe_name = secure_filename(file.filename)
    if "." not in safe_name:
        return jsonify({"error": "Geçersiz dosya adı."}), 400
    ext = safe_name.rsplit(".", 1)[1].lower()
    # Prevent non-admins from uploading code files
    if ext in CODE_EXTENSIONS and sender != "moderator":
        return jsonify({"error": "Kod dosyalarını yalnızca adminler yükleyebilir."}), 403
    stored_name = f"{uuid.uuid4().hex}.{ext}"
    file.save(UPLOAD_FOLDER / stored_name)
    url = url_for("static", filename=f"uploads/{stored_name}")
    # Determine kind
    if ext in IMAGE_EXTENSIONS:
        kind = "image"
    elif ext in VIDEO_EXTENSIONS:
        kind = "video"
    elif ext in AUDIO_EXTENSIONS:
        kind = "audio"
    elif ext in CODE_EXTENSIONS:
        kind = "code"
    else:
        kind = "file"

    if room_id:
        room = ensure_room(room_id, user_id, username)
        name_field = rooms.get(room_id, {}).get("ai_name", "Makarna AI") if sender == "moderator" else room.get("username", "Kullanıcı")
        message = {
            "id": uuid.uuid4().hex,
            "kind": kind,
            "sender": sender,
            "name": name_field,
            "room_id": room_id,
            "user_id": room["user_id"],
            "url": url,
            "filename": safe_name,
            "created_at": now_iso(),
        }
        append_message(room_id, message)
        socketio.emit("chat_message", message, room=room_id)
        socketio.emit("admin_message", message, room="admins")

    return jsonify({"url": url, "filename": safe_name})


@socketio.on("connect")
def on_connect():
    emit("bot_status", {"bot_aktif": bot_aktif})
    # map session user_id to this socket id for moderation actions
    try:
        uid = session.get("user_id")
        if uid:
            user_sid_map.setdefault(uid, set()).add(request.sid)
    except Exception:
        pass
    # If this connected session is linked to a banned username, disconnect
    try:
        uname = session.get('username')
        if uname:
            store = load_auth_store()
            acct = store.get('users',{}).get(uname) or store.get('admins',{}).get(uname)
            if acct and acct.get('banned'):
                emit('auth_error', {'error': 'Hesabınız yasaklandı.'})
                socketio.disconnect(request.sid)
    except Exception:
        pass


@app.before_request
def try_remember_login():
    # If user already logged in via session, nothing to do
    try:
        if session.get('user_ok') or session.get('admin_ok'):
            return
        store = load_auth_store()
        # check user cookie
        token = request.cookies.get('makarna_rem_user')
        if token:
            for uname, acct in store.get('users', {}).items():
                if acct.get('remember_token') == token:
                    # check expiry
                    bu = acct.get('remember_until')
                    ok = True
                    if bu:
                        try:
                            until = datetime.fromisoformat(bu)
                            if datetime.now(timezone.utc) > until:
                                ok = False
                        except Exception:
                            ok = False
                    if ok:
                        session.clear()
                        session['user_ok'] = True
                        session['username'] = uname
                        session['user_id'] = uuid.uuid4().hex[:12]
                        return
        # check admin cookie
        token = request.cookies.get('makarna_rem_admin')
        if token:
            for uname, acct in store.get('admins', {}).items():
                if acct.get('remember_token') == token:
                    bu = acct.get('remember_until')
                    ok = True
                    if bu:
                        try:
                            until = datetime.fromisoformat(bu)
                            if datetime.now(timezone.utc) > until:
                                ok = False
                        except Exception:
                            ok = False
                    if ok:
                        session.clear()
                        session['admin_ok'] = True
                        session['admin_username'] = uname
                        return
    except Exception:
        pass


@socketio.on("disconnect")
def on_disconnect():
    # remove from sid index and user_sid_map
    sid_index.pop(request.sid, None)
    try:
        # remove sid from any user mapping
        for uid, sids in list(user_sid_map.items()):
            if request.sid in sids:
                sids.discard(request.sid)
                if not sids:
                    user_sid_map.pop(uid, None)
    except Exception:
        pass


@socketio.on("admin_join")
def admin_join():
    if not is_admin_logged_in():
        emit("admin_error", {"error": "Yetkisiz erişim."})
        return
    join_room("admins")
    emit("bot_status", {"bot_aktif": bot_aktif})
    emit("rooms_snapshot", public_room_snapshot())
    emit("admin_chat_history", admin_messages[-200:])


@socketio.on("admin_chat")
def admin_chat(data):
    if not is_admin_logged_in():
        emit("admin_error", {"error": "Yetkisiz erişim."})
        return
    text = str(data.get("text", "")).strip()
    if not text:
        return
    message = {
        "id": uuid.uuid4().hex,
        "kind": "text",
        "sender": "admin",
        "name": session.get("admin_username", "admin"),
        "room_id": "admins",
        "user_id": None,
        "text": text,
        "created_at": now_iso(),
    }
    admin_messages.append(message)
    # persist admin chat
    save_state()
    socketio.emit("admin_chat_message", message, room="admins")


@socketio.on('admin_kick')
def admin_kick(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    user_id = data.get('user_id')
    reason = data.get('reason')
    if not user_id:
        emit('admin_error', {'error': 'user_id gerekli.'})
        return
    kick_user_by_user_id(user_id, reason=reason)
    socketio.emit('admin_message', {'id': uuid.uuid4().hex, 'kind': 'system', 'sender': 'system', 'name': 'Sistem', 'text': f'Kullanıcı {user_id} atıldı', 'created_at': now_iso()}, room='admins')


@socketio.on('admin_ban')
def admin_ban(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    username = data.get('username')
    user_id = data.get('user_id')
    reason = data.get('reason')
    minutes = data.get('minutes')
    # Normalize minutes: accept numeric strings or numbers, treat empty string as None
    minutes_val = None
    if minutes is not None and str(minutes).strip() != '':
        try:
            minutes_val = int(str(minutes).strip())
        except Exception:
            minutes_val = None
    if username:
        ok = ban_user_by_username(username, reason=reason, minutes=minutes_val)
    elif user_id:
        # map user_id to username (search store)
        store = load_auth_store()
        uname = None
        for k,v in store.get('users',{}).items():
            # no direct mapping stored: rely on session mapping
            if v.get('user_id') == user_id:
                uname = k; break
        ok = False
        if uname:
            ok = ban_user_by_username(uname, reason=reason, minutes=minutes)
    else:
        emit('admin_error', {'error': 'username veya user_id gerekli.'})
        return
    if ok:
        socketio.emit('admin_message', {'id': uuid.uuid4().hex, 'kind': 'system', 'sender': 'system', 'name': 'Sistem', 'text': f'Kullanıcı {username or user_id} yasaklandı', 'created_at': now_iso()}, room='admins')
    else:
        emit('admin_error', {'error': 'Kullanıcı bulunamadı.'})


@socketio.on('admin_unban')
def admin_unban(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    username = data.get('username')
    user_id = data.get('user_id')
    if username:
        ok = unban_user_by_username(username)
    elif user_id:
        # map user_id to username (search store)
        store = load_auth_store()
        uname = None
        for k,v in store.get('users',{}).items():
            if v.get('user_id') == user_id:
                uname = k; break
        ok = False
        if uname:
            ok = unban_user_by_username(uname)
    else:
        emit('admin_error', {'error': 'username veya user_id gerekli.'})
        return
    if ok:
        socketio.emit('admin_message', {'id': uuid.uuid4().hex, 'kind': 'system', 'sender': 'system', 'name': 'Sistem', 'text': f'Kullanıcı {username or user_id} yasaktan çıkarıldı', 'created_at': now_iso()}, room='admins')
    else:
        emit('admin_error', {'error': 'Kullanıcı bulunamadı.'})


@socketio.on('admin_warn')
def admin_warn(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    username = data.get('username')
    reason = data.get('reason')
    if not username:
        emit('admin_error', {'error': 'username gerekli.'})
        return
    ok = warn_user_by_username(username, reason=reason)
    if ok:
        socketio.emit('admin_message', {'id': uuid.uuid4().hex, 'kind': 'system', 'sender': 'system', 'name': 'Sistem', 'text': f'Kullanıcı {username} uyarıldı', 'created_at': now_iso()}, room='admins')
    else:
        emit('admin_error', {'error': 'Kullanıcı bulunanamadı.'})


@socketio.on('admin_mute')
def admin_mute(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    username = data.get('username')
    minutes = data.get('minutes')
    if not username:
        emit('admin_error', {'error': 'username gerekli.'})
        return
    ok = mute_user_by_username(username, minutes=minutes)
    if ok:
        socketio.emit('admin_message', {'id': uuid.uuid4().hex, 'kind': 'system', 'sender': 'system', 'name': 'Sistem', 'text': f'Kullanıcı {username} susturuldu', 'created_at': now_iso()}, room='admins')
    else:
        emit('admin_error', {'error': 'Kullanıcı bulunamadı.'})


@socketio.on('admin_unmute')
def admin_unmute(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    username = data.get('username')
    if not username:
        emit('admin_error', {'error': 'username gerekli.'})
        return
    ok = unmute_user_by_username(username)
    if ok:
        socketio.emit('admin_message', {'id': uuid.uuid4().hex, 'kind': 'system', 'sender': 'system', 'name': 'Sistem', 'text': f'Kullanıcı {username} konuşma hakkı geri verildi', 'created_at': now_iso()}, room='admins')
    else:
        emit('admin_error', {'error': 'Kullanıcı bulunamadı.'})


@socketio.on('admin_promote')
def admin_promote(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    username = data.get('username')
    if not username:
        emit('admin_error', {'error': 'username gerekli.'})
        return
    ok = promote_user_to_admin(username)
    if ok:
        socketio.emit('admin_message', {'id': uuid.uuid4().hex, 'kind': 'system', 'sender': 'system', 'name': 'Sistem', 'text': f'Kullanıcı {username} admin yapıldı', 'created_at': now_iso()}, room='admins')
    else:
        emit('admin_error', {'error': 'Kullanıcı bulunamadı veya zaten admin olabilir.'})


@socketio.on('admin_demote')
def admin_demote(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    username = data.get('username')
    if not username:
        emit('admin_error', {'error': 'username gerekli.'})
        return
    ok = demote_admin_to_user(username)
    if ok:
        socketio.emit('admin_message', {'id': uuid.uuid4().hex, 'kind': 'system', 'sender': 'system', 'name': 'Sistem', 'text': f'Admin {username} normal kullanıcıya çevrildi', 'created_at': now_iso()}, room='admins')
    else:
        emit('admin_error', {'error': 'Admin bulunamadı veya zaten kullanıcı olabilir.'})


@socketio.on('admin_list_bans')
def admin_list_bans(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    bans = list_bans()
    emit('admin_bans_list', {'bans': bans})


@socketio.on('admin_list_users')
def admin_list_users(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    users = list_users()
    emit('admin_users_list', {'users': users})


@socketio.on('admin_force_logout')
def admin_force_logout(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    username = data.get('username')
    user_id = data.get('user_id')
    ok = False
    if username:
        ok = force_logout_username(username)
    elif user_id:
        # clear remember tokens for any account with a matching stored user_id
        store = load_auth_store()
        for scope in ('users','admins'):
            for uname, acct in store.get(scope, {}).items():
                if acct.get('user_id') == user_id:
                    acct.pop('remember_token', None)
                    acct.pop('remember_until', None)
                    ok = True
        save_auth_store(store)
        # also attempt to kick by user_id
        try:
            kick_user_by_user_id(user_id, reason='Force logout by admin')
        except Exception:
            pass
    else:
        emit('admin_error', {'error': 'username veya user_id gerekli.'})
        return
    if ok:
        socketio.emit('admin_message', {'id': uuid.uuid4().hex, 'kind': 'system', 'sender': 'system', 'name': 'Sistem', 'text': f'Kullanıcı {username or user_id} oturumu sonlandırıldı', 'created_at': now_iso()}, room='admins')
    else:
        emit('admin_error', {'error': 'Kullanıcı bulunamadı.'})


@socketio.on('admin_regen_codes')
def admin_regen_codes(data):
    if not is_admin_logged_in():
        emit('admin_error', {'error': 'Yetkisiz erişim.'})
        return
    new_code = regenerate_admin_registration_code()
    new_share = regenerate_admin_share_token()
    emit('admin_regenerated_codes', {'registration_code': new_code, 'share_token': new_share})


@socketio.on("join_room")
def on_join_room(data):
    if not is_user_logged_in():
        emit("auth_error", {"error": "Kullanıcı girişi gerekli."})
        return
    room_id = str(data.get("room_id") or uuid.uuid4().hex[:10])
    user_id = get_user_id()
    username = session.get("username", "user")
    room = ensure_room(room_id, user_id, username)
    if room["user_id"] != user_id:
        emit("auth_error", {"error": "Bu odaya erişim yetkiniz yok."})
        return
    join_room(room_id)
    sid_index[request.sid] = {"room_id": room_id, "user_id": user_id}
    emit("room_joined", {"room_id": room_id, "user_id": user_id, "history": room["history"]})


@socketio.on("leave_room")
def on_leave_room(data):
    room_id = str(data.get("room_id", ""))
    if room_id:
        leave_room(room_id)


@socketio.on("user_message")
def on_user_message(data):
    if not is_user_logged_in():
        emit("auth_error", {"error": "Kullanıcı girişi gerekli."})
        return

    room_id = str(data.get("room_id", "")).strip()
    text = str(data.get("text", "")).strip()
    if not room_id or not text:
        return

    user_id = get_user_id()
    username = session.get("username", "user")
    room = ensure_room(room_id, user_id, username)
    if room["user_id"] != user_id:
        emit("auth_error", {"error": "Bu odaya erişim yetkiniz yok."})
        return

    message = {
        "id": uuid.uuid4().hex,
        "kind": "text",
        "sender": "user",
        "name": username,
        "room_id": room_id,
        "user_id": room["user_id"],
        "text": text,
        "created_at": now_iso(),
    }
    append_message(room_id, message)
    emit("chat_message", message, room=room_id)
    socketio.emit("admin_message", message, room="admins")

    if bot_aktif:
        try:
            answer_text = ai_answer(room_id)
        except Exception as exc:
            answer_text = f"Gemini servisine ulaşılamadı: {exc}"
        answer = {
            "id": uuid.uuid4().hex,
            "kind": "text",
            "sender": "ai",
            "name": rooms.get(room_id, {}).get("ai_name", "Makarna AI"),
            "room_id": room_id,
            "user_id": room["user_id"],
            "text": answer_text,
            "created_at": now_iso(),
        }
        append_message(room_id, answer)
        socketio.emit("chat_message", answer, room=room_id)
        socketio.emit("admin_message", answer, room="admins")


@socketio.on("toggle_bot")
def toggle_bot(data):
    global bot_aktif
    if not is_admin_logged_in():
        emit("admin_error", {"error": "Yetkisiz erişim."})
        return
    bot_aktif = bool(data.get("bot_aktif"))
    socketio.emit("bot_status", {"bot_aktif": bot_aktif})


@socketio.on("moderator_message")
def moderator_message(data):
    if not is_admin_logged_in():
        emit("admin_error", {"error": "Yetkisiz erişim."})
        return
    if bot_aktif:
        emit("admin_error", {"error": "Direkt mesaj için canlı destek modunu açın."})
        return

    room_id = str(data.get("room_id", "")).strip()
    text = str(data.get("text", "")).strip()
    if not room_id or not text or room_id not in rooms:
        return

    message = {
        "id": uuid.uuid4().hex,
        "kind": "text",
        "sender": "moderator",
        "name": "Makarna AI",
        "room_id": room_id,
        "user_id": rooms[room_id]["user_id"],
        "text": text,
        "created_at": now_iso(),
    }
    append_message(room_id, message)
    socketio.emit("chat_message", message, room=room_id)
    socketio.emit("admin_message", message, room="admins")


@socketio.on("global_announcement")
def global_announcement(data):
    if not is_admin_logged_in():
        emit("admin_error", {"error": "Yetkisiz erişim."})
        return
    text = str(data.get("text", "")).strip()
    if not text:
        return
    message = {
        "id": uuid.uuid4().hex,
        "kind": "system",
        "sender": "system",
        "name": "Sistem Duyurusu",
        "text": text,
        "created_at": now_iso(),
    }
    for room_id in rooms:
        room_message = {**message, "room_id": room_id, "user_id": rooms[room_id]["user_id"]}
        append_message(room_id, room_message)
        socketio.emit("chat_message", room_message, room=room_id)
    socketio.emit("global_announcement", message)
    socketio.emit("admin_message", message, room="admins")


@socketio.on("request_close")
def request_close(data):
    # A user requests that admins close a room. This only notifies admins.
    if not is_user_logged_in():
        emit("auth_error", {"error": "Kullanıcı girişi gerekli."})
        return
    room_id = str(data.get("room_id", "")).strip()
    if not room_id or room_id not in rooms:
        emit("auth_error", {"error": "Geçersiz oda."})
        return
    notice = {
        "type": "request_close",
        "room_id": room_id,
        "user_id": get_user_id(),
        "username": session.get("username", "user"),
        "text": f"Kullanıcı {session.get('username','user')} bu odanın kapatılmasını istiyor (Oda ID: {room_id})",
        "created_at": now_iso(),
    }
    socketio.emit("admin_notice", notice, room="admins")
    emit("request_close_sent", {"ok": True})


if __name__ == "__main__":
    # Print admin registration info and a protected share URL for easy sharing (use carefully)
    try:
        local_url = "http://127.0.0.1:5000/admin-code?share=" + ADMIN_SHARE_TOKEN
        print("Admin registration code:", ADMIN_REGISTRATION_CODE)
        print("Local admin-code endpoint:", local_url)
        print("Ngrok share example:", "https://<your-ngrok>.ngrok.io/admin-code?share=" + ADMIN_SHARE_TOKEN)
    except Exception:
        pass

    # Optional: start ngrok automatically when MAKARNA_AUTO_NGROK env var is set
    AUTO_NGROK = os.getenv("MAKARNA_AUTO_NGROK", "").lower() in ("1", "true", "yes")
    if AUTO_NGROK:
        try:
            from pyngrok import ngrok, conf
            import atexit

            ngrok_token = os.getenv("NGROK_AUTHTOKEN") or os.getenv("MAKARNA_NGROK_TOKEN")
            if ngrok_token:
                conf.get_default().auth_token = ngrok_token

            public_tunnel = ngrok.connect(addr=5000, bind_tls=True)
            public_url = public_tunnel.public_url
            print("ngrok public url:", public_url)
            print("Admin-code via ngrok:", f"{public_url}/admin-code?share={ADMIN_SHARE_TOKEN}")

            def _shutdown_ngrok():
                try:
                    ngrok.disconnect(public_tunnel.public_url)
                    ngrok.kill()
                except Exception:
                    pass

            atexit.register(_shutdown_ngrok)
        except Exception as exc:
            print("Failed to start ngrok automatically:", exc)

    socketio.run(app, host="127.0.0.1", port=5000, debug=True, allow_unsafe_werkzeug=True)
