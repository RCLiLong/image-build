"""Registry 访问控制 + 品牌设置。

拉取鉴权：nginx 对 /v2/ 与 /ui/ 发 auth_request → 本模块 /api/docker-auth 校验。
- 默认：必须用平台账号（docker login）拉取；
- 管理员可把某个仓库设为「公开」→ 匿名可拉取（推送仍需登录）。
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from . import auth, db, registry_api
from .auth import require_admin

router = APIRouter(tags=["access"])

_READ_METHODS = ("GET", "HEAD")
_PATH_KEYWORDS = ("manifests", "blobs", "tags")


def _repo_from_uri(uri: str) -> str | None:
    """从 /v2/<repo>/manifests|blobs|tags/... 中解析仓库名。"""
    path = (uri or "").split("?")[0]
    if not path.startswith("/v2/"):
        return None
    parts = path.split("/")
    for idx, seg in enumerate(parts):
        if seg in _PATH_KEYWORDS:
            repo = "/".join(parts[2:idx])
            return repo or None
    return None


def _basic_credentials(header_value: str | None) -> tuple[str, str] | None:
    if not header_value or not header_value.lower().startswith("basic "):
        return None
    import base64

    try:
        raw = base64.b64decode(header_value[6:].strip()).decode("utf-8", "replace")
        username, _, password = raw.partition(":")
        return username, password
    except Exception:  # noqa: BLE001
        return None


@router.get("/api/docker-auth")
def docker_auth(request: Request):
    """nginx auth_request 子请求：200 = 放行，401 = 需要登录。"""
    uri = request.headers.get("X-Original-URI", "")
    method = (request.headers.get("X-Original-Method") or "GET").upper()
    repo = _repo_from_uri(uri)

    # 公开仓库：只放行读操作（GET/HEAD），推送仍需登录
    if repo and method in _READ_METHODS and db.is_repo_public(repo):
        return Response(status_code=200)

    # 不再允许匿名探测 /v2/ 基础接口：docker 会据此判断是否需要 login
    creds = _basic_credentials(request.headers.get("Authorization"))
    if creds and auth.verify_credentials(*creds):
        return Response(status_code=200)

    return Response(
        status_code=401,
        headers={"WWW-Authenticate": 'Basic realm="Wolfi Registry"'},
        content=(
            '{"errors":[{"code":"UNAUTHORIZED",'
            '"message":"需要登录：docker login <本机地址> -u <平台用户名>"}]}'
        ).encode("utf-8"),
        media_type="application/json",
    )


# ---------------------------------------------------------------------------
# 仓库访问列表 / 设置公开
# ---------------------------------------------------------------------------
@router.get("/api/repos-access")
def list_repo_access(user: dict = Depends(auth.get_current_user)):
    access = db.get_repo_access_map()
    try:
        repos = registry_api.catalog()
    except registry_api.RegistryError:
        repos = []
    merged = [{"name": r, "public": bool(access.get(r, False))} for r in repos]
    # 登记过但当前目录不可见的仓库也一并返回（便于取消公开）
    known = {m["name"] for m in merged}
    for name, pub in access.items():
        if name not in known:
            merged.append({"name": name, "public": pub})
    merged.sort(key=lambda m: (not m["public"], m["name"]))
    return {"items": merged}


@router.put("/api/repos-access/{name:path}")
def set_repo_access(name: str, body: dict, admin: dict = Depends(require_admin)):
    name = (name or "").strip("/")
    if not name or not re.fullmatch(r"[a-z0-9]+([._/-][a-z0-9]+)*", name):
        raise HTTPException(422, "仓库名不合法")
    db.set_repo_public(name, bool(body.get("public")))
    return {"ok": True, "name": name, "public": bool(body.get("public"))}


# ---------------------------------------------------------------------------
# 品牌设置
# ---------------------------------------------------------------------------
_URL_RE = re.compile(r"^(https?://[^\s\"']{1,500}|data:image/[a-zA-Z+]+;base64,[A-Za-z0-9+/=]{16,})$")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


@router.get("/api/branding")
def get_branding():
    """公开接口：登录页需要先拿到品牌信息。"""
    return db.get_branding()


@router.put("/api/branding")
def put_branding(body: dict, admin: dict = Depends(require_admin)):
    title = str(body.get("brand_title") or "").strip()
    if not title:
        raise HTTPException(422, "品牌名称不能为空")
    if len(title) > 80:
        raise HTTPException(422, "品牌名称过长（≤80 字符）")

    out = {"brand_title": title}
    for field, label in (
        ("brand_logo", "Logo 地址"),
        ("brand_background", "背景图地址"),
    ):
        val = str(body.get(field) or "").strip()
        if val and not _URL_RE.match(val):
            raise HTTPException(422, f"{label}需为 http(s) 图片地址或以 data:image/ 开头的 base64")
        out[field] = val

    email = str(body.get("brand_contact_email") or "").strip()
    if email and not _EMAIL_RE.match(email):
        raise HTTPException(422, "联系邮箱格式不正确")
    out["brand_contact_email"] = email

    for k, v in out.items():
        db.set_setting(k, v)
    return {"ok": True, **db.get_branding()}
