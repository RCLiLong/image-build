"""用户管理（仅管理员）：创建 / 改角色 / 启停 / 重置密码 / 删除。"""
from fastapi import APIRouter, Depends, HTTPException

from . import auth, db
from .schemas import PasswordResetIn, UserCreateIn, UserPatchIn

router = APIRouter(prefix="/api/users", tags=["users"],
                  dependencies=[Depends(auth.require_admin)])


def _load_or_404(user_id: int) -> dict:
    user = db.get_user(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    return user


def _guard_last_admin(target: dict, new_role: str | None, new_enabled: bool) -> None:
    """保证系统始终至少保留一个启用的管理员。"""
    if target["role"] != "admin":
        return
    demoting = new_role is not None and new_role != "admin"
    disabling = not new_enabled
    if not (demoting or disabling):
        return
    if target["enabled"] and target["role"] == "admin":
        admins = db.query(
            "SELECT COUNT(*) AS c FROM users WHERE role='admin' AND enabled=1"
        )[0]["c"]
        if admins <= 1:
            raise HTTPException(
                status_code=400, detail="系统至少需要保留一名启用的管理员"
            )


@router.get("")
def list_users():
    rows = db.query(
        "SELECT * FROM users WHERE username != ? ORDER BY (role='admin') DESC, id ASC",
        (db.SERVICE_USER,),
    )
    return [db.user_public(r) for r in rows]


@router.post("")
def create_user(body: UserCreateIn, admin: dict = Depends(auth.require_admin)):
    if db.get_user_by_name(body.username) is not None:
        raise HTTPException(status_code=409, detail="用户名已存在")
    uid = db.execute(
        "INSERT INTO users(username, pw_hash, role, enabled, created_at, created_by) "
        "VALUES(?,?,?,1,?,?)",
        (body.username, auth.hash_password(body.password), body.role,
         db.now(), admin["username"]),
    )
    return db.user_public(db.get_user(uid))


@router.patch("/{user_id}")
def patch_user(user_id: int, body: UserPatchIn):
    target = _load_or_404(user_id)
    new_role = body.role
    new_enabled = bool(target["enabled"]) if body.enabled is None else body.enabled
    if new_role is None and body.enabled is None:
        raise HTTPException(status_code=422, detail="没有需要修改的字段")
    _guard_last_admin(target, new_role, new_enabled)
    db.execute(
        "UPDATE users SET role=?, enabled=? WHERE id=?",
        (new_role if new_role is not None else target["role"],
         1 if new_enabled else 0, user_id),
    )
    return db.user_public(db.get_user(user_id))


@router.post("/{user_id}/reset-password")
def reset_password(user_id: int, body: PasswordResetIn):
    _load_or_404(user_id)
    db.execute(
        "UPDATE users SET pw_hash=? WHERE id=?",
        (auth.hash_password(body.new_password), user_id),
    )
    return {"ok": True, "message": "密码已重置"}


@router.delete("/{user_id}")
def delete_user(user_id: int, admin: dict = Depends(auth.require_admin)):
    target = _load_or_404(user_id)
    if target["id"] == admin["id"]:
        raise HTTPException(status_code=400, detail="不能删除自己")
    _guard_last_admin(target, "user", True)
    db.execute("DELETE FROM users WHERE id=?", (user_id,))
    return {"ok": True, "message": f"用户 {target['username']} 已删除"}
