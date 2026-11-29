"""认证与公共配置路由。"""
from fastapi import APIRouter, Depends, HTTPException

from . import auth, config, db, ops, packages
from .schemas import LoginIn, PasswordChangeIn

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _user_out(user: dict) -> dict:
    return db.user_public(user)


@router.post("/login")
def login(body: LoginIn):
    user = auth.verify_credentials(body.username, body.password)
    if user is None:
        exists = db.get_user_by_name(body.username.strip())
        if exists is not None and not exists["enabled"]:
            raise HTTPException(status_code=403, detail="账号已被禁用，请联系管理员")
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if user["username"] == db.SERVICE_USER:
        raise HTTPException(status_code=403, detail="该账号仅用于平台内部推送")
    return {"token": auth.create_token(user), "user": _user_out(user)}


@router.get("/me")
def me(user: dict = Depends(auth.get_current_user)):
    return _user_out(user)


@router.post("/password")
def change_password(
    body: PasswordChangeIn, user: dict = Depends(auth.get_current_user)
):
    if not auth.verify_password(body.old_password, user["pw_hash"]):
        raise HTTPException(status_code=422, detail="旧密码不正确")
    db.execute(
        "UPDATE users SET pw_hash=? WHERE id=?",
        (auth.hash_password(body.new_password), user["id"]),
    )
    return {"ok": True, "message": "密码已修改"}


# ---------- 公共配置（登录后可用，前端展示用） ----------
config_router = APIRouter(prefix="/api/config", tags=["config"])


@config_router.get("")
def get_config(user: dict = Depends(auth.get_current_user)):
    return {
        # 生效的 registry 对外地址（DB 设置优先，未设置时为部署 env 默认值）
        "registry_addr": db.effective_registry_addr(),
        # 兼容旧前端字段
        "registry_push_addr": db.effective_registry_addr(),
        "registry_internal": config.REGISTRY_INTERNAL,
        # 平台对外地址（可为空 = 前端自动用当前访问地址）
        "platform_url": db.effective_platform_url(),
        # Registry UI 地址（可为空 = 前端自动用 当前地址 + /ui/）
        "registry_ui_url": db.effective_ui_url(),
        # Registry UI 容器是否启用（可选组件，默认关闭）
        "ui_available": ops.registry_ui_available(),
        "build_timeout": config.BUILD_TIMEOUT,
        "max_workers": config.MAX_WORKERS,
        "package_total": packages.total(),
        "app_version": config.APP_VERSION,
    }
