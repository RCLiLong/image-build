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
