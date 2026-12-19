"""Item repository — lost and found reports.

Public queries never select ``private_details`` or embedding BLOBs.
"""
from __future__ import annotations

from ..connection import execute, query_all, query_one, query_value, utcnow
from .users import _escape_like

ITEM_COLS = """
    i.id, i.user_id, i.type, i.title, i.description, i.category, i.color, i.brand,
    i.location_id, i.location_detail, i.latitude, i.longitude, i.event_date, i.image_path,
    i.status, i.created_at, i.updated_at,
    (i.text_embedding IS NOT NULL)  AS has_text_embedding,
    (i.image_embedding IS NOT NULL) AS has_image_embedding,
    l.name AS location_name, l.latitude AS location_lat, l.longitude AS location_lng,
    u.full_name AS reporter_name
"""
ITEM_FROM = "FROM items i LEFT JOIN locations l ON l.id = i.location_id JOIN users u ON u.id = i.user_id"

SORTS = {
    "newest": "i.created_at DESC, i.id DESC",
    "oldest": "i.created_at ASC, i.id ASC",
    "event": "i.event_date DESC, i.id DESC",
    "title": "i.title COLLATE NOCASE ASC",
}

UPDATABLE = {
    "title", "description", "category", "color", "brand", "location_id", "location_detail",
    "latitude", "longitude", "event_date", "image_path", "private_details", "status",
}


def create(**fields) -> int:
    cols = [
        "user_id", "type", "title", "description", "category", "color", "brand", "location_id",
        "location_detail", "latitude", "longitude", "event_date", "image_path", "private_details",
    ]
    values = [fields.get(c) for c in cols]
    placeholders = ", ".join("?" for _ in cols)
    return execute(f"INSERT INTO items ({', '.join(cols)}) VALUES ({placeholders})", values)


def get(item_id: int):
    return query_one(f"SELECT {ITEM_COLS} {ITEM_FROM} WHERE i.id = ?", (item_id,))


def get_private_details(item_id: int) -> str | None:
    """Admin/finder-only."""
    return query_value("SELECT private_details FROM items WHERE id = ?", (item_id,))


def get_with_embeddings(item_id: int):
    return query_one(
        f"SELECT {ITEM_COLS}, i.text_embedding, i.image_embedding, i.embedding_version {ITEM_FROM} WHERE i.id = ?",
        (item_id,),
    )


def update(item_id: int, **fields) -> None:
    sets, params = [], []
    for key, value in fields.items():
        if key not in UPDATABLE:
            raise ValueError(f"Field not updatable: {key}")
        sets.append(f"{key} = ?")
        params.append(value)
    if not sets:
        return
    sets.append("updated_at = ?")
    params += [utcnow(), item_id]
    execute(f"UPDATE items SET {', '.join(sets)} WHERE id = ?", params)


def set_status(item_id: int, status: str, conn=None, commit: bool = True) -> None:
    execute("UPDATE items SET status = ?, updated_at = ? WHERE id = ?", (status, utcnow(), item_id),
            conn=conn, commit=commit)


def set_embeddings(item_id: int, text_blob: bytes | None, image_blob: bytes | None, version: str,
                   conn=None) -> None:
    execute(
        "UPDATE items SET text_embedding = ?, image_embedding = ?, embedding_version = ? WHERE id = ?",
        (text_blob, image_blob, version, item_id),
        conn=conn,
    )


def delete(item_id: int) -> None:
    execute("DELETE FROM items WHERE id = ?", (item_id,))


def search(item_type: str | None = None, category: str | None = None, location_id: int | None = None,
           status: str | None = None, q: str | None = None, user_id: int | None = None,
           statuses: list[str] | None = None, sort: str = "newest", limit: int = 24, offset: int = 0,
           date_from: str | None = None, date_to: str | None = None):
    where, params = ["1=1"], []
    if item_type in ("lost", "found"):
        where.append("i.type = ?")
        params.append(item_type)
    if category:
        where.append("i.category = ?")
        params.append(category)
    if location_id:
        where.append("i.location_id = ?")
        params.append(location_id)
    if status:
        where.append("i.status = ?")
        params.append(status)
    elif statuses:
        where.append(f"i.status IN ({', '.join('?' for _ in statuses)})")
        params += statuses
    if user_id:
        where.append("i.user_id = ?")
        params.append(user_id)
    if date_from:
        where.append("i.event_date >= ?")
        params.append(date_from)
    if date_to:
        where.append("i.event_date <= ?")
        params.append(date_to)
    if q:
        like = f"%{_escape_like(q.strip())}%"
        where.append(
            "(i.title LIKE ? ESCAPE '\\' OR i.description LIKE ? ESCAPE '\\' OR i.brand LIKE ? ESCAPE '\\'"
            " OR i.color LIKE ? ESCAPE '\\' OR l.name LIKE ? ESCAPE '\\')"
        )
        params += [like] * 5
    clause = " AND ".join(where)
    order = SORTS.get(sort, SORTS["newest"])
    total = query_value(f"SELECT COUNT(*) {ITEM_FROM} WHERE {clause}", params, default=0)
    rows = query_all(
        f"SELECT {ITEM_COLS} {ITEM_FROM} WHERE {clause} ORDER BY {order} LIMIT ? OFFSET ?",
        params + [limit, offset],
    )
    return rows, total


def get_many(ids: list[int]):
    if not ids:
        return []
    rows = query_all(
        f"SELECT {ITEM_COLS} {ITEM_FROM} WHERE i.id IN ({', '.join('?' for _ in ids)})", ids
    )
    by_id = {r["id"]: r for r in rows}
    return [by_id[i] for i in ids if i in by_id]


def matching_candidates(item_type: str, exclude_user_id: int):
    """Open items of the given type with embeddings, for the AI matcher."""
    return query_all(
        """SELECT i.id, i.user_id, i.type, i.category, i.location_id, i.latitude, i.longitude,
                  i.event_date, i.text_embedding, i.image_embedding, i.embedding_version,
                  l.latitude AS location_lat, l.longitude AS location_lng
           FROM items i LEFT JOIN locations l ON l.id = i.location_id
           WHERE i.type = ? AND i.status IN ('open', 'matched') AND i.user_id != ?
                 AND i.text_embedding IS NOT NULL""",
        (item_type, exclude_user_id),
    )


def semantic_pool(item_type: str | None = None, category: str | None = None,
                  location_id: int | None = None, statuses=("open", "matched")):
    """Items + text embeddings for semantic retrieval (chatbot / AI search)."""
    where = [f"i.status IN ({', '.join('?' for _ in statuses)})", "i.text_embedding IS NOT NULL"]
    params: list = list(statuses)
    if item_type:
        where.append("i.type = ?")
        params.append(item_type)
    if category:
        where.append("i.category = ?")
        params.append(category)
    if location_id:
        where.append("i.location_id = ?")
        params.append(location_id)
    return query_all(
        f"SELECT i.id, i.text_embedding FROM items i WHERE {' AND '.join(where)}", params
    )


def all_ids_for_reindex():
    return [r["id"] for r in query_all("SELECT id FROM items ORDER BY id")]


def map_items(category: str | None = None, item_type: str | None = None):
    where = ["i.status IN ('open', 'matched', 'claimed')",
             "(i.latitude IS NOT NULL OR l.latitude IS NOT NULL)"]
    params = []
    if category:
        where.append("i.category = ?")
        params.append(category)
    if item_type in ("lost", "found"):
        where.append("i.type = ?")
        params.append(item_type)
    return query_all(
        f"SELECT {ITEM_COLS} {ITEM_FROM} WHERE {' AND '.join(where)} ORDER BY i.created_at DESC LIMIT 500",
        params,
    )


def count(item_type: str | None = None, status: str | None = None, user_id: int | None = None) -> int:
    where, params = ["1=1"], []
    if item_type:
        where.append("type = ?")
        params.append(item_type)
    if status:
        where.append("status = ?")
        params.append(status)
    if user_id:
        where.append("user_id = ?")
        params.append(user_id)
    return query_value(f"SELECT COUNT(*) FROM items WHERE {' AND '.join(where)}", params, default=0)
