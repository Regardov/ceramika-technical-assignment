"""Password hashing and session management."""

import hashlib
import hmac
import secrets
import time

from app.database import one, update

from .audit import audit
from .validation import require, text

USER_QUERY = """SELECT u.id,u.login,u.name,u.shift,r.code role,r.name role_name,d.name department,
 u.password_hash FROM users u JOIN roles r ON r.id=u.role_id JOIN departments d ON d.id=u.department_id"""


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310000)
    return salt.hex() + "$" + digest.hex()


SESSION_DURATION_SECONDS = 12 * 60 * 60


def verify_password(password, stored_hash):
    salt = bytes.fromhex(stored_hash.split("$", 1)[0])
    return hmac.compare_digest(stored_hash, hash_password(password, salt))


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def login(db, data):
    user = one(db, USER_QUERY + " WHERE u.login=%s", (text(data, "login"),))
    password = text(data, "password")
    require(
        user and verify_password(password, user["password_hash"]),
        "Проверьте логин и пароль.",
        401,
    )
    user.pop("password_hash")
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute("DELETE FROM sessions WHERE expires<=%s", (now,))
    db.execute(
        "INSERT INTO sessions(token, user_id, expires) VALUES (%s, %s, %s)",
        (token_digest(token), user["id"], now + SESSION_DURATION_SECONDS),
    )
    return {"user": user, "token": token}


def authenticate(db, token):
    user = one(
        db,
        USER_QUERY
        + " JOIN sessions s ON s.user_id=u.id WHERE s.token=%s AND s.expires>%s",
        (token_digest(token), int(time.time())),
    )
    require(user, "Сеанс завершён. Войдите снова.", 401)
    password_hash = user.pop("password_hash")
    return user, password_hash


def logout(db, token):
    db.execute("DELETE FROM sessions WHERE token=%s", (token_digest(token),))
    return {}


def change_password(db, user_id, token, password_hash, data):
    require(
        verify_password(text(data, "current"), password_hash), "Текущий пароль неверен."
    )
    password = text(data, "password")
    require(len(password) >= 8, "Новый пароль должен содержать минимум 8 символов.")
    update(db, "users", user_id, {"password_hash": hash_password(password)})
    db.execute(
        "DELETE FROM sessions WHERE user_id=%s AND token<>%s",
        (user_id, token_digest(token)),
    )
    audit(db, user_id, "Изменён пароль", "users", user_id)
    return {}
