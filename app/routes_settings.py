"""平台设置（管理员）：对外地址（即时生效）+ Registry 存储后端（重启生效）。"""
import re

from fastapi import APIRouter, Depends, HTTPException

from . import config, db, ops
from .auth import require_admin
from .schemas import SettingsIn, StorageIn

router = APIRouter(prefix="/api/settings", tags=["settings"])


# ---------------------------------------------------------------------------
# 对外地址
# ---------------------------------------------------------------------------
def _clean_addr(value: str, field: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,200}", value):
        raise HTTPException(422, f"{field} 格式不正确（形如 registry.example.com 或 192.168.1.10:8080）")
    return value


def _clean_url(value: str, field: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if not re.fullmatch(r"https?://[A-Za-z0-9._~:/?#@!$&'()*+,;=%-]{1,300}", value):
        raise HTTPException(422, f"{field} 格式不正确（需以 http:// 或 https:// 开头）")
    return value.rstrip("/")


@router.get("")
def get_settings(admin: dict = Depends(require_admin)):
    cfg = ops.get_storage_config()
    return {
        "addresses": {
            "registry_addr": db.get_setting("registry_addr") or "",
            "platform_url": db.effective_platform_url(),
            "ui_url": db.get_setting("ui_url") or "",
        },
        "effective": {
            "registry_addr": db.effective_registry_addr(),
            "platform_url": db.effective_platform_url(),
            "ui_url": db.effective_ui_url(),
            "registry_env_default": config.REGISTRY_PUSH_ADDR,
        },
        "storage": cfg,
        "storage_runtime": ops.registry_runtime_state(),
        "registry_container": config.REGISTRY_CONTAINER,
    }


@router.put("")
def put_settings(body: SettingsIn, admin: dict = Depends(require_admin)):
    if body.registry_addr is not None:
        db.set_setting("registry_addr", _clean_addr(body.registry_addr, "Registry 对外地址"))
    if body.platform_url is not None:
        db.set_setting("platform_url", _clean_url(body.platform_url, "平台对外地址"))
    if body.ui_url is not None:
        db.set_setting("ui_url", _clean_url(body.ui_url, "Registry UI 地址"))
    return {
        "ok": True,
        "registry_addr": db.effective_registry_addr(),
        "platform_url": db.effective_platform_url(),
        "ui_url": db.effective_ui_url(),
    }


# ---------------------------------------------------------------------------
# Registry 存储后端（写入 env 文件 + 重启 registry 容器）
# ---------------------------------------------------------------------------
@router.post("/registry-storage")
def apply_registry_storage(body: StorageIn, admin: dict = Depends(require_admin)):
    cfg = ops.validate_storage_config(body.model_dump())
    ops.write_storage_config(cfg)
    result = ops.restart_container(config.REGISTRY_CONTAINER)
    result["config"] = cfg
    if not result["ok"]:
        result["hint"] = (
            "容器未能保持运行，常见原因：S3 地址/密钥/Bucket 错误。"
            "可在下方日志中查看报错，修正后重新应用；或切回「本地磁盘」恢复。"
        )
    return result


# ---------------------------------------------------------------------------
# 第三方镜像仓库凭据（拉取私有基础镜像用）
# ---------------------------------------------------------------------------
_HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,250}(:[0-9]{1,5})?$")


@router.get("/external-registries")
def get_external(admin: dict = Depends(require_admin)):
    return {"items": [
        {"host": h, "username": u, "password": p}
        for h, u, p in db.get_external_registries()
    ]}


@router.put("/external-registries")
def put_external(body: dict, admin: dict = Depends(require_admin)):
    items = body.get("items") or []
    if not isinstance(items, list):
        raise HTTPException(422, "items 必须是列表")
    if len(items) > 20:
        raise HTTPException(422, "最多配置 20 个第三方仓库")
    clean = []
    for it in items:
        host = str((it or {}).get("host") or "").strip().lower()
        user = str((it or {}).get("username") or "").strip()
        pwd = str((it or {}).get("password") or "")
        if not host and not user and not pwd:
            continue
        if not _HOST_RE.match(host):
            raise HTTPException(422, f"仓库地址格式不正确：{host!r}（例如 ghcr.io 或 harbor.example.com:443）")
        if not user:
            raise HTTPException(422, f"{host} 缺少用户名")
        if not pwd:
            raise HTTPException(422, f"{host} 缺少密码/令牌")
        if re.search(r"[\r\n\t]", user + pwd):
            raise HTTPException(422, f"{host} 的凭据包含非法字符")
        clean.append({"host": host, "username": user, "password": pwd})
    db.set_external_registries(clean)
    return {"ok": True, "items": clean}


@router.post("/external-registries/test")
def test_external(body: dict, admin: dict = Depends(require_admin)):
    """用 docker login 验证一组凭据是否可用（不落盘，仅验证）。"""
    host = str(body.get("host") or "").strip().lower()
    user = str(body.get("username") or "").strip()
    pwd = str(body.get("password") or "")
    if not _HOST_RE.match(host):
        raise HTTPException(422, "仓库地址格式不正确")
    if not user or not pwd:
        raise HTTPException(422, "需要用户名和密码/令牌")

    import subprocess

    try:
        proc = subprocess.run(
            ["docker", "login", host, "-u", user, "--password-stdin"],
            input=pwd, capture_output=True, text=True, timeout=60,
        )
    except FileNotFoundError:
        raise HTTPException(500, "未找到 docker CLI")
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "docker login 超时")

    out = ((proc.stdout or "") + (proc.stderr or "")).strip()[-400:]
    ok = proc.returncode == 0
    if ok:
        subprocess.run(["docker", "logout", host], capture_output=True, text=True, timeout=30)
    return {"ok": ok, "detail": "登录成功" if ok else out, "host": host}
