"""Registry v2 HTTP API 客户端（catalog / tags / 删除标签）。"""
import hashlib
import json
import urllib.error
import urllib.request

from . import config

_ACCEPT_MANIFESTS = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    ]
)


class RegistryError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _request(method: str, path: str, headers: dict | None = None,
             timeout: int = 10) -> tuple[int, dict, bytes]:
    url = f"{config.REGISTRY_INTERNAL}{path}"
    req = urllib.request.Request(url, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers.items()), e.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise RegistryError(
            502,
            f"无法连接 Registry（{config.REGISTRY_INTERNAL}）：{_err_reason(e)}。"
            "请确认 registry 容器已启动。",
        )


def _err_reason(e: Exception) -> str:
    return getattr(getattr(e, "reason", None), "strerror", None) or str(e)


def _hget(headers: dict, name: str) -> str | None:
    for k, v in headers.items():
        if k.lower() == name.lower():
            return v
    return None


def ping() -> dict:
    try:
        status, _, _ = _request("GET", "/v2/")
        return {"ok": status in (200, 401), "status": status,
                "registry": config.REGISTRY_INTERNAL}
    except RegistryError as e:
        return {"ok": False, "error": e.message, "registry": config.REGISTRY_INTERNAL}


def catalog(limit: int = 1000) -> list[str]:
    status, _, body = _request("GET", f"/v2/_catalog?n={limit}")
    if status != 200:
        raise RegistryError(502, f"读取镜像仓库目录失败（HTTP {status}）")
    try:
        repos = json.loads(body.decode("utf-8")).get("repositories") or []
        return repos
    except (ValueError, UnicodeDecodeError):
        raise RegistryError(502, "Registry 返回了无法解析的目录数据")


def tags(name: str, limit: int = 1000) -> list[str]:
    status, _, body = _request("GET", f"/v2/{name}/tags/list?n={limit}")
    if status == 404:
        raise RegistryError(404, f"仓库 {name} 不存在或尚无标签")
    if status != 200:
        raise RegistryError(502, f"读取 {name} 标签列表失败（HTTP {status}）")
    try:
        return json.loads(body.decode("utf-8")).get("tags") or []
    except (ValueError, UnicodeDecodeError):
        raise RegistryError(502, "Registry 返回了无法解析的标签数据")


def delete_tag(name: str, tag: str) -> dict:
    """删除标签 = 先取 manifest 摘要，再 DELETE。"""
    status, headers, body = _request(
        "GET", f"/v2/{name}/manifests/{tag}", headers={"Accept": _ACCEPT_MANIFESTS}
    )
    if status == 404:
        raise RegistryError(404, f"镜像 {name}:{tag} 不存在")
    if status != 200:
        raise RegistryError(502, f"读取镜像 manifest 失败（HTTP {status}）")

    digest = _hget(headers, "Docker-Content-Digest")
    if not digest:
        # 兜底：registry 未回摘要头时，用 manifest 原文计算 sha256
        digest = "sha256:" + hashlib.sha256(body).hexdigest()

    status2, _, _ = _request("DELETE", f"/v2/{name}/manifests/{digest}")
    if status2 == 404:
        raise RegistryError(404, f"镜像 {name}:{tag} 已被删除")
    if status2 != 202:
        raise RegistryError(502, f"删除 {name}:{tag} 失败（HTTP {status2}）")
    return {"name": name, "tag": tag, "digest": digest}
