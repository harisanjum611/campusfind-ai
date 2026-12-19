"""User repository — all SQL touching the ``users`` table."""
from __future__ import annotations

from ..connection import execute, query_all, query_one, query_value, utcnow

PUBLIC_COLS = (
    "id, full_name, email, student_id, role, department, phone, bio, avatar_path, "
    "total_points, is_active, created_at, last_login_at"
)


def get_by_id(user_id: int):
    return query_one(f"SELECT {PUBLIC_COLS} FROM users WHERE id = ?", (user_id,))


def get_auth_by_email(email: str):
    """Includes password_hash — only for authentication code paths."""
    return query_one(
        f"SELECT {PUBLIC_COLS}, password_hash FROM users WHERE email = ? COLLATE NOCASE", (email,)
    )


def get_password_hash(user_id: int) -> str | None:
    return query_value("SELECT password_hash FROM users WHERE id = ?", (user_id,))


def email_exists(email: str, exclude_id: int | None = None) -> bool:
    return bool(
        query_value(
            "SELECT 1 FROM users WHERE email = ? COLLATE NOCASE AND id != ?",
            (email, exclude_id or -1),
        )
    )


def student_id_exists(student_id: str, exclude_id: int | None = None) -> bool:
    return bool(
        query_value("SELECT 1 FROM users WHERE student_id = ? AND id != ?", (student_id, exclude_id or -1))
    )


def create(full_name: str, email: str, password_hash: str, role: str = "student",
           student_id: str | None = None, department: str | None = None, phone: str | None = None) -> int:
    return execute(
        """INSERT INTO users (full_name, email, password_hash, role, student_id, department, phone)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (full_name, email.lower(), password_hash, role, student_id, department, phone),
    )


def update_profile(user_id: int, full_name: str, department: str | None, phone: str | None,
                   bio: str | None) -> None:
    execute(
        "UPDATE users SET full_name = ?, department = ?, phone = ?, bio = ? WHERE id = ?",
        (full_name, department, phone, bio, user_id),
    )


def update_avatar(user_id: int, avatar_path: str | None) -> None:
    execute("UPDATE users SET avatar_path = ? WHERE id = ?", (avatar_path, user_id))


def update_password(user_id: int, password_hash: str) -> None:
    execute("UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user_id))


def touch_login(user_id: int) -> None:
    execute("UPDATE users SET last_login_at = ? WHERE id = ?", (utcnow(), user_id))


def set_active(user_id: int, active: bool) -> None:
    execute("UPDATE users SET is_active = ? WHERE id = ?", (1 if active else 0, user_id))


def delete(user_id: int) -> None:
    execute("DELETE FROM users WHERE id = ?", (user_id,))


def list_users(role: str | None = None, search: str | None = None, status: str | None = None,
               limit: int = 25, offset: int = 0):
    where, params = ["1=1"], []
    if role:
        where.append("role = ?")
        params.append(role)
    if status == "active":
        where.append("is_active = 1")
    elif status == "suspended":
        where.append("is_active = 0")
    if search:
        like = f"%{_escape_like(search)}%"
        where.append("(full_name LIKE ? ESCAPE '\\' OR email LIKE ? ESCAPE '\\' OR student_id LIKE ? ESCAPE '\\')")
        params += [like, like, like]
    clause = " AND ".join(where)
    total = query_value(f"SELECT COUNT(*) FROM users WHERE {clause}", params, default=0)
    rows = query_all(
        f"""SELECT {PUBLIC_COLS},
                   (SELECT COUNT(*) FROM items WHERE items.user_id = users.id) AS item_count
            FROM users WHERE {clause} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?""",
        params + [limit, offset],
    )
    return rows, total


def list_admin_ids() -> list[int]:
    return [r["id"] for r in query_all("SELECT id FROM users WHERE role = 'admin' AND is_active = 1")]


def list_active_student_ids() -> list[int]:
    return [r["id"] for r in query_all("SELECT id FROM users WHERE role = 'student' AND is_active = 1")]


def leaderboard(limit: int = 10):
    return query_all(
        """SELECT id, full_name, department, avatar_path, total_points FROM users
           WHERE role = 'student' AND is_active = 1 AND total_points > 0
           ORDER BY total_points DESC, id ASC LIMIT ?""",
        (limit,),
    )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
