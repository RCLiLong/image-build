"""SQLite 存储（用户 + 构建记录），线程安全（单连接 + 全局锁）。"""
import json
import sqlite3
import threading
from datetime import datetime

from . import config

LOCK = threading.RLock()
_conn: sqlite3.Connection | None = None


def now() -> str:
    """服务器本地时间（容器内时区由 TZ 环境变量控制）。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _connect() -> None:
    global _conn
    _conn = sqlite3.connect(str(config.DB_PATH), check_same_thread=False)
    _conn.row_factory = sqlite3.Row
    _conn.execute("PRAGMA journal_mode=WAL")
    _conn.execute("PRAGMA busy_timeout=5000")


def query(sql: str, params: tuple = ()) -> list[dict]:
    with LOCK:
        rows = _conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def query_one(sql: str, params: tuple = ()) -> dict | None:
    with LOCK:
        row = _conn.execute(sql, params).fetchone()
        return dict(row) if row else None


def execute(sql: str, params: tuple = ()) -> int:
    with LOCK:
        cur = _conn.execute(sql, params)
        _conn.commit()
        return cur.lastrowid


_SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    username    TEXT UNIQUE NOT NULL,
    pw_hash     TEXT NOT NULL,
    role        TEXT NOT NULL DEFAULT 'user',
    enabled     INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL,
    created_by  TEXT NOT NULL DEFAULT 'system'
);
CREATE TABLE IF NOT EXISTS builds(
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    username    TEXT NOT NULL,
    repo        TEXT NOT NULL,
    tag         TEXT NOT NULL,
    base_image  TEXT NOT NULL,
    packages    TEXT NOT NULL DEFAULT '[]',
    spec        TEXT NOT NULL,
    dockerfile  TEXT,
    status      TEXT NOT NULL DEFAULT 'queued',
    push_status TEXT NOT NULL DEFAULT '',
    log         TEXT NOT NULL DEFAULT '',
    error       TEXT,
    created_at  TEXT NOT NULL,
    started_at  TEXT,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS settings(
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS repo_access(
    name       TEXT PRIMARY KEY,
    is_public  INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dockerfile_history(
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    username     TEXT NOT NULL,
    repo         TEXT NOT NULL DEFAULT '',
    tag          TEXT NOT NULL DEFAULT '',
    content      TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    UNIQUE(user_id, content_hash)
);
CREATE INDEX IF NOT EXISTS idx_df_hist_user ON dockerfile_history(user_id);
CREATE INDEX IF NOT EXISTS idx_builds_user ON builds(user_id);
CREATE INDEX IF NOT EXISTS idx_builds_status ON builds(status);
"""

SERVICE_USER = "__builder__"
SERVICE_PASS_KEY = "service_user_password"


def init_db(hash_password_fn) -> None:
    """建表 + 种子账号 + 重置服务重启前的中断构建。只在应用启动时调用一次。"""
    _connect()
    with LOCK:
        _conn.executescript(_SCHEMA)
        _conn.commit()

    # 服务重启：未完成的构建标记为失败
    execute(
        "UPDATE builds SET status='failed', error='服务重启导致构建中断', "
        "finished_at=? WHERE status IN ('queued','running')",
        (now(),),
    )

    count = query_one("SELECT COUNT(*) AS c FROM users")["c"]
    if count == 0:
        for username, password, role in (
            (config.ADMIN_USER, config.ADMIN_PASSWORD, "admin"),
            (config.NORMAL_USER, config.NORMAL_PASSWORD, "user"),
        ):
            execute(
                "INSERT INTO users(username, pw_hash, role, enabled, created_at, created_by) "
                "VALUES(?,?,?,?,?,?)",
                (username, hash_password_fn(password), role, 1, now(), "system"),
            )

    # 内置服务账号：供平台构建管道 docker login 推送（不出现在用户列表）
    import secrets

    if get_user_by_name(SERVICE_USER) is None:
        service_pwd = secrets.token_urlsafe(24)
        set_setting(SERVICE_PASS_KEY, service_pwd)
        execute(
            "INSERT INTO users(username, pw_hash, role, enabled, created_at, created_by) "
            "VALUES(?,?,?,?,?,?)",
            (SERVICE_USER, hash_password_fn(service_pwd), "user", 1, now(), "system"),
        )
    elif not get_setting(SERVICE_PASS_KEY):
        # 账号存在但密码丢失（如手工插入），重新生成并同步
        service_pwd = secrets.token_urlsafe(24)
        set_setting(SERVICE_PASS_KEY, service_pwd)
        execute(
            "UPDATE users SET pw_hash=? WHERE username=?",
            (hash_password_fn(service_pwd), SERVICE_USER),
        )


# ---------- 仓库访问控制 ----------
def is_repo_public(name: str) -> bool:
    row = query_one("SELECT is_public FROM repo_access WHERE name=?", (name,))
    return bool(row and row["is_public"])


def set_repo_public(name: str, public: bool) -> None:
    execute(
        "INSERT INTO repo_access(name, is_public, updated_at) VALUES(?,?,?) "
        "ON CONFLICT(name) DO UPDATE SET is_public=excluded.is_public, "
        "updated_at=excluded.updated_at",
        (name, 1 if public else 0, now()),
    )


def get_repo_access_map() -> dict[str, bool]:
    return {r["name"]: bool(r["is_public"]) for r in query("SELECT name, is_public FROM repo_access")}


# ---------- 自定义 Dockerfile 历史 ----------
DF_HISTORY_KEEP = 30


def save_dockerfile_history(user_id: int, username: str, repo: str, tag: str,
                            content: str) -> int:
    """同一用户相同内容只保留一条（更新 repo/tag/时间）；每人最多保留 30 条。"""
    import hashlib

    content = (content or "").replace("\r\n", "\n")
    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    existing = query_one(
        "SELECT id FROM dockerfile_history WHERE user_id=? AND content_hash=?",
        (user_id, content_hash),
    )
    if existing:
        execute(
            "UPDATE dockerfile_history SET repo=?, tag=?, created_at=? WHERE id=?",
            (repo, tag, now(), existing["id"]),
        )
        return int(existing["id"])

    new_id = execute(
        "INSERT INTO dockerfile_history(user_id, username, repo, tag, content, "
        "content_hash, created_at) VALUES(?,?,?,?,?,?,?)",
        (user_id, username, repo, tag, content, content_hash, now()),
    )
    # 裁剪：仅保留最近 N 条
    rows = query(
        "SELECT id FROM dockerfile_history WHERE user_id=? ORDER BY id DESC",
        (user_id,),
    )
    for r in rows[DF_HISTORY_KEEP:]:
        execute("DELETE FROM dockerfile_history WHERE id=?", (r["id"],))
    return int(new_id)


def list_dockerfile_history(user_id: int, limit: int = 20) -> list[dict]:
    rows = query(
        "SELECT id, repo, tag, content, created_at FROM dockerfile_history "
        "WHERE user_id=? ORDER BY id DESC LIMIT ?",
        (user_id, max(1, min(limit, 100))),
    )
    out = []
    for r in rows:
        content = r["content"] or ""
        first_from = ""
        for line in content.split("\n"):
            s = line.strip()
            if s.upper().startswith("FROM"):
                first_from = s
                break
        out.append({
            "id": r["id"],
            "repo": r["repo"],
            "tag": r["tag"],
            "created_at": r["created_at"],
            "size": len(content),
            "lines": content.count("\n") + 1,
            "first_from": first_from,
        })
    return out


def get_dockerfile_history(entry_id: int, user_id: int) -> dict | None:
    return query_one(
        "SELECT id, repo, tag, content, created_at FROM dockerfile_history "
        "WHERE id=? AND user_id=?",
        (entry_id, user_id),
    )


def delete_dockerfile_history(entry_id: int, user_id: int) -> bool:
    row = get_dockerfile_history(entry_id, user_id)
    if row is None:
        return False
    execute("DELETE FROM dockerfile_history WHERE id=? AND user_id=?",
            (entry_id, user_id))
    return True


# ---------- 品牌设置 ----------
BRAND_DEFAULTS = {
    "brand_title": "Wolfi 镜像构建平台",
    "brand_logo": "",
    "brand_background": "",
    "brand_contact_email": "",
}


def get_branding() -> dict:
    out = dict(BRAND_DEFAULTS)
    for k in BRAND_DEFAULTS:
        v = get_setting(k)
        if v is not None:
            out[k] = v
    return out


# ---------- 用户 ----------
def get_user_by_name(username: str) -> dict | None:
    return query_one("SELECT * FROM users WHERE username=?", (username,))


def get_user(user_id: int) -> dict | None:
    return query_one("SELECT * FROM users WHERE id=?", (user_id,))


def user_public(u: dict) -> dict:
    return {
        "id": u["id"],
        "username": u["username"],
        "role": u["role"],
        "enabled": bool(u["enabled"]),
        "created_at": u["created_at"],
        "created_by": u["created_by"],
    }


# ---------- 设置（平台设置页） ----------
def get_setting(key: str, default: str | None = None) -> str | None:
    row = query_one("SELECT value FROM settings WHERE key=?", (key,))
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    execute(
        "INSERT INTO settings(key, value, updated_at) VALUES(?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        (key, value, now()),
    )


def get_all_settings() -> dict:
    return {r["key"]: r["value"] for r in query("SELECT key, value FROM settings")}


def effective_registry_addr() -> str:
    """推送/拉取显示与实际 push 使用的 registry 地址（DB 设置优先）。"""
    return (get_setting("registry_addr") or "").strip() or config.REGISTRY_PUSH_ADDR


def effective_platform_url() -> str:
    return (get_setting("platform_url") or "").strip()


def effective_ui_url() -> str:
    return (get_setting("ui_url") or "").strip()


# ---------- 第三方镜像仓库凭据 ----------
EXTERNAL_KEY = "external_registries"


def get_external_registries() -> list[tuple[str, str, str]]:
    """[(host, username, password), ...]"""
    raw = get_setting(EXTERNAL_KEY) or "[]"
    try:
        items = json.loads(raw)
    except (ValueError, TypeError):
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        host = str(it.get("host") or "").strip()
        user = str(it.get("username") or "").strip()
        pwd = str(it.get("password") or "")
        if host and user and pwd:
            out.append((host, user, pwd))
    return out


def set_external_registries(items: list[dict]) -> None:
    clean = []
    for it in items:
        clean.append({
            "host": str(it.get("host") or "").strip(),
            "username": str(it.get("username") or "").strip(),
            "password": str(it.get("password") or ""),
        })
    set_setting(EXTERNAL_KEY, json.dumps(clean, ensure_ascii=False))


# ---------- 构建 ----------
BUILD_PUBLIC_COLS = (
    "id, user_id, username, repo, tag, base_image, packages, status, "
    "push_status, error, created_at, started_at, finished_at"
)
