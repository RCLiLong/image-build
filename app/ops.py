"""基础设施操作：Registry 存储配置下发 + 容器重启/状态检查。

registry 容器为定制镜像：启动时读取 /data/registry-config.env（由本模块生成）。
修改存储配置 = 写 env 文件 + docker restart（entrypoint 重新生成 config.yml）。
"""
import re
import subprocess
import time

from fastapi import HTTPException

from . import config, db

ENV_FILE = config.DATA_DIR / "registry-config.env"

_STORAGE_DEFAULTS = {
    "backend": "filesystem",
    "transfer": "relay",
}


# ---------------------------------------------------------------------------
# registry-config.env 读写
# ---------------------------------------------------------------------------
def _parse_env_file() -> dict:
    out = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def get_storage_config() -> dict:
    """当前生效的存储配置（env 文件为空时即内置默认 filesystem）。"""
    envs = _parse_env_file()
    cfg = {
        "backend": envs.get("BACKEND", _STORAGE_DEFAULTS["backend"]),
        "transfer": envs.get("TRANSFER", _STORAGE_DEFAULTS["transfer"]),
        "s3": {
            "endpoint": envs.get("S3_ENDPOINT", ""),
            "region": envs.get("S3_REGION", "us-east-1"),
            "bucket": envs.get("S3_BUCKET", ""),
            "accesskey": envs.get("S3_ACCESSKEY", ""),
            "secretkey": envs.get("S3_SECRETKEY", ""),
            "pathstyle": envs.get("S3_PATHSTYLE", "false") == "true",
            "secure": envs.get("S3_SECURE", "true") == "true",
            "prefix": envs.get("S3_PREFIX", "/"),
        },
    }
    if cfg["backend"] not in ("filesystem", "s3"):
        cfg["backend"] = "filesystem"
    return cfg


def validate_storage_config(body: dict) -> dict:
    backend = body.get("backend", "filesystem")
    if backend not in ("filesystem", "s3"):
        raise HTTPException(422, "存储后端只能是 filesystem 或 s3")
    transfer = body.get("transfer", "relay")
    if transfer not in ("relay", "direct"):
        raise HTTPException(422, "传输模式只能是 relay（registry 中转）或 direct（对象存储直连）")
    if backend == "filesystem":
        transfer = "relay"  # 本地磁盘无直连概念

    s3_in = body.get("s3") or {}
    s3: dict = {}
    if backend == "s3":
        for field, pattern, msg, default in (
            ("endpoint", r"^[a-zA-Z0-9][a-zA-Z0-9.:/-]{0,199}$",
             "S3 Endpoint 格式不正确（形如 https://oss-cn-x.aliyuncs.com 或 minio:9000，可留空表示 AWS 默认）", ""),
            ("region", r"^[a-zA-Z0-9-]{1,32}$", "S3 Region 格式不正确", "us-east-1"),
            ("bucket", r"^[a-zA-Z0-9][a-zA-Z0-9._-]{2,62}$", "S3 Bucket 名称不合法", None),
            ("accesskey", r"^\S{1,200}$", "AccessKey 不能包含空白字符", None),
            ("secretkey", r"^\S{1,200}$", "SecretKey 不能包含空白字符", None),
            ("prefix", r"^/?[A-Za-z0-9._/-]{0,199}/?$", "路径前缀格式不正确（例如 /registry）", "/"),
        ):
            val = str(s3_in.get(field, "") or "").strip()
            if val == "" and default is None:
                raise HTTPException(422, msg)
            if val and not re.fullmatch(pattern, val):
                raise HTTPException(422, msg)
            if field == "prefix" and val and not val.startswith("/"):
                val = "/" + val
            s3[field] = val if val != "" else default

        if not s3.get("accesskey") or not s3.get("secretkey") or not s3.get("bucket"):
            raise HTTPException(422, "S3 后端需要填写 Bucket / AccessKey / SecretKey")
        s3["pathstyle"] = bool(s3_in.get("pathstyle", False))
        s3["secure"] = bool(s3_in.get("secure", True))

    return {"backend": backend, "transfer": transfer, "s3": s3}


def write_storage_config(cfg: dict) -> None:
    s3 = cfg.get("s3", {})
    lines = [
        "# 由 Wolfi Image Builder 平台设置生成，registry 容器启动时读取",
        f"BACKEND={cfg['backend']}",
        f"TRANSFER={cfg['transfer']}",
        f"S3_ENDPOINT={s3.get('endpoint', '')}",
        f"S3_REGION={s3.get('region', 'us-east-1')}",
        f"S3_BUCKET={s3.get('bucket', '')}",
        f"S3_ACCESSKEY={s3.get('accesskey', '')}",
        f"S3_SECRETKEY={s3.get('secretkey', '')}",
        f"S3_PATHSTYLE={'true' if s3.get('pathstyle') else 'false'}",
        f"S3_SECURE={'true' if s3.get('secure', True) else 'false'}",
        f"S3_PREFIX={s3.get('prefix', '/')}",
    ]
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# docker 容器操作（通过挂载的 docker.sock）
# ---------------------------------------------------------------------------
def _docker(args: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            ["docker", *args], capture_output=True, text=True, timeout=timeout,
        )
        return proc.returncode, (proc.stdout + proc.stderr).strip()
    except FileNotFoundError:
        return 1, "未找到 docker CLI（容器内需安装 docker-cli 并挂载 docker.sock）"
    except subprocess.TimeoutExpired:
        return 1, "docker 命令超时"


def container_status(name: str) -> str:
    rc, out = _docker(
        ["ps", "-a", "--filter", f"name=^/{name}$", "--format", "{{.Status}}"],
        timeout=20,
    )
    return out.strip() if rc == 0 and out.strip() else "未知（无法查询容器状态）"


def container_log_tail(name: str, tail: int = 25) -> str:
    rc, out = _docker(["logs", "--tail", str(tail), name], timeout=20)
    return out.strip() if rc == 0 else f"(读取日志失败: {out.strip()[:200]})"


def restart_container(name: str, wait_seconds: float = 5.0) -> dict:
    """重启容器并回查状态。返回 {ok, status, logs}。"""
    rc, out = _docker(["restart", name], timeout=90)
    if rc != 0:
        return {"ok": False, "status": out.strip()[:300] or "restart 失败", "logs": ""}

    # 等待容器内的服务真正起来（registry 冷启动约 1-3s）
    deadline = time.time() + max(2.0, wait_seconds)
    status = ""
    while time.time() < deadline:
        status = container_status(name)
        if status.startswith("Up"):
            time.sleep(1.0)
            status = container_status(name)  # 再确认一次，防止秒退
            break
        time.sleep(0.8)

    ok = status.startswith("Up")
    return {
        "ok": ok,
        "status": status or "未知",
        "logs": container_log_tail(name),
    }


def registry_runtime_state() -> dict:
    """Registry 容器运行状态 + 后端连通性（/v2 探活）。"""
    from . import registry_api

    return {
        "container": container_status(config.REGISTRY_CONTAINER),
        "ping": registry_api.ping(),
    }


_UI_CACHE = {"ts": 0.0, "available": False}


def registry_ui_available(ttl: float = 20.0) -> bool:
    """探测 Registry UI 容器是否启用（默认不启动，可 docker compose --profile ui 开）。"""
    import urllib.request

    now_ts = time.time()
    if now_ts - _UI_CACHE["ts"] < ttl:
        return _UI_CACHE["available"]
    ok = False
    try:
        req = urllib.request.Request(config.REGISTRY_UI_INTERNAL + "/", method="HEAD")
        with urllib.request.urlopen(req, timeout=2) as resp:
            ok = 200 <= resp.status < 400
    except Exception:  # noqa: BLE001
        ok = False
    _UI_CACHE.update(ts=now_ts, available=ok)
    return ok
