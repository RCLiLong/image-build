"""Registry 浏览：目录 / 标签列表 / 删除（管理员）。"""
from fastapi import APIRouter, Depends, HTTPException

from . import auth, config, registry_api

router = APIRouter(prefix="/api/registry", tags=["registry"])


def _wrap(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except registry_api.RegistryError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)


@router.get("/status")
def status(user: dict = Depends(auth.get_current_user)):
    return registry_api.ping()


@router.get("/repos")
def repos(user: dict = Depends(auth.get_current_user)):
    return {"repositories": _wrap(registry_api.catalog)}


@router.get("/repos/{name:path}/tags")
def repo_tags(name: str, user: dict = Depends(auth.get_current_user)):
    name = name.strip("/")
    if not name:
        raise HTTPException(status_code=422, detail="仓库名不能为空")
    tag_list = _wrap(registry_api.tags, name)
    return {"name": name, "tags": tag_list}


@router.delete("/repos/{name:path}/tags/{tag}")
def delete_tag(
    name: str, tag: str, admin: dict = Depends(auth.require_admin)
):
    name = name.strip("/")
    if not name:
        raise HTTPException(status_code=422, detail="仓库名不能为空")
    return _wrap(registry_api.delete_tag, name, tag)
