"""镜像分析：拉取第三方镜像 → inspect → 探测发行版 → 推荐 Wolfi 组件。

用于「模仿现有镜像 → Wolfi 基础镜像」功能。
"""
import json
import re
import subprocess

from fastapi import HTTPException

from . import db, packages

# 关键词 → Wolfi 包（仅在包目录中确实存在时才推荐）
_SUGGEST = [
    (r"\bnginx\b", "nginx-mainline", "Nginx Web 服务器"),
    (r"\bredis\b", "valkey-9.1", "Valkey（Redis 兼容）"),
    (r"\bvalkey\b", "valkey-9.1", "Valkey"),
    (r"\bpython\b|\bpy\d", "python-3.12", "Python 3.12 运行时"),
    (r"\bnode(js)?\b", "nodejs-20", "Node.js 20 运行时"),
    (r"\bphp\b", "php-8.3", "PHP 8.3 运行时"),
    (r"\bruby\b", "ruby-3.3", "Ruby 3.3 运行时"),
    (r"\b(java|jdk|jre|openjdk)\b", "openjdk-17", "OpenJDK 17 运行时"),
    (r"\b(golang|go1\.)\b", "go-1.24", "Go 1.24 工具链"),
    (r"\bpostgres", "postgresql-13", "PostgreSQL 数据库"),
    (r"\bmysql\b|\bmariadb\b", "mysql-9.1", "MySQL 数据库"),
    (r"\bmemcached\b", "memcached", "Memcached 缓存"),
    (r"\bhaproxy\b", "haproxy-3.4", "HAProxy 负载均衡"),
    (r"\bcaddy\b", "caddy", "Caddy Web 服务器"),
    (r"\bbusybox\b", "busybox", "BusyBox 工具集"),
    (r"\b(git|gitea|gitlab)\b", "git", "Git 版本控制"),
    (r"\b(curl|wget)\b", "curl", "curl 传输工具"),
    (r"\bsupervisor", "supervisor", "Supervisor 进程管理"),
]

_ALWAYS = [("ca-certificates-bundle", "CA 根证书"), ("tzdata", "时区数据")]

_MIN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$")


def _run(args: list[str], timeout: int = 600) -> tuple[int, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except FileNotFoundError:
        return 1, "未找到 docker CLI"
    except subprocess.TimeoutExpired:
        return 1, f"命令超时：{' '.join(args[:3])}"


def _exists(name: str) -> bool:
    packages.load()
    return packages.exists(name)


def suggest_packages(image: str, config: dict) -> list[dict]:
    haystack = " ".join([
        image,
        " ".join(config.get("entrypoint") or []),
        " ".join(config.get("cmd") or []),
        " ".join(f"{k}={v}" for k, v in (config.get("env") or {}).items()),
        " ".join((config.get("labels") or {}).keys()),
    ]).lower()

    out: list[dict] = []
    seen: set[str] = set()
    for pattern, pkg, reason in _SUGGEST:
        if re.search(pattern, haystack) and pkg not in seen and _exists(pkg):
            seen.add(pkg)
            out.append({"name": pkg, "reason": reason})
    for pkg, reason in _ALWAYS:
        if pkg not in seen and _exists(pkg):
            seen.add(pkg)
            out.append({"name": pkg, "reason": reason})
    return out


def detect_distro(history: str, image: str, config: dict) -> dict:
    text = (history or "").lower()
    evidence: list[str] = []
    family = "unknown"

    if "apk add" in text or "apk_archive" in text:
        family = "alpine"
        evidence.append("构建历史使用 apk add → Alpine (musl)")
    if "apt-get" in text or re.search(r"\bapt\s+install", text):
        if family == "unknown":
            family = "debian"
        evidence.append("构建历史使用 apt → Debian/Ubuntu (glibc)")
    if re.search(r"\b(yum|dnf|microdnf)\b", text):
        if family == "unknown":
            family = "rhel"
        evidence.append("构建历史使用 yum/dnf → RHEL 系 (glibc)")
    if "wolfi" in text or "cgr.dev/chainguard" in text:
        family = "wolfi"
        evidence.append("构建历史或基础镜像来自 Wolfi/Chainguard")

    base_label = (config.get("labels") or {}).get("org.opencontainers.image.base.name", "")
    if base_label:
        evidence.append(f"基础镜像标签：{base_label}")
        if "wolfi" in base_label:
            family = "wolfi"
        elif "alpine" in base_label:
            family = "alpine"
        elif "debian" in base_label or "ubuntu" in base_label:
            family = "debian"

    tag = image.rsplit(":", 1)[-1].lower() if ":" in image.rsplit("/", 1)[-1] else ""
    for suffix, fam in (("-alpine", "alpine"), ("-slim", "debian"),
                        ("bookworm", "debian"), ("bullseye", "debian"),
                        ("bionic", "debian"), ("focal", "debian"),
                        ("jammy", "debian"), ("noble", "debian"),
                        ("wolfi", "wolfi"), ("-distroless", "debian")):
        if tag.startswith(suffix.lstrip("-")) and family == "unknown":
            family = fam
            evidence.append(f"tag 后缀 {suffix} 推断")
    return {"family": family, "evidence": evidence}


def inspect_image(ref: str, admin_writer_log: bool = False) -> dict:
    ref = (ref or "").strip()
    if not ref or not _MIN_RE.match(ref):
        raise HTTPException(422, "镜像地址格式不正确（例如 nginx:1.27-alpine 或 ghcr.io/org/app:v1）")

    # 1) 先尝试本地已有，没有再 pull（pull 前登录已配置的第三方仓库）
    rc, _ = _run(["docker", "image", "inspect", ref], timeout=30)
    pull_log = ""
    if rc != 0:
        for host, user, pwd in db.get_external_registries():
            if ref.startswith(host + "/"):
                _docker_login(host, user, pwd)
        rc2, pull_log = _run(["docker", "pull", ref], timeout=900)
        if rc2 != 0:
            raise HTTPException(502, f"拉取镜像失败：{pull_log.strip()[-500:]}")

    # 2) inspect
    rc, out = _run(["docker", "image", "inspect", ref], timeout=60)
    if rc != 0:
        raise HTTPException(502, f"无法读取镜像信息：{out.strip()[-300:]}")
    try:
        info = json.loads(out)[0]
    except (ValueError, IndexError):
        raise HTTPException(502, "docker inspect 返回格式异常")

    cfg = info.get("Config") or {}
    env_list = cfg.get("Env") or []
    env = {}
    for item in env_list:
        if "=" in item:
            k, _, v = item.partition("=")
            env[k] = v

    ports = []
    for k in (cfg.get("ExposedPorts") or {}):
        try:
            ports.append(int(str(k).split("/")[0]))
        except ValueError:
            pass

    config_summary = {
        "env": env,
        "entrypoint": cfg.get("Entrypoint") or [],
        "cmd": cfg.get("Cmd") or [],
        "workdir": cfg.get("WorkingDir") or "",
        "user": cfg.get("User") or "",
        "ports": ports,
        "labels": cfg.get("Labels") or {},
        "volumes": list((cfg.get("Volumes") or {}).keys()),
    }

    # 3) 构建历史（用于发行版探测）
    _rc, hist = _run(["docker", "history", "--no-trunc", "--format", "{{.CreatedBy}}", ref],
                     timeout=60)

    distro = detect_distro(hist, ref, config_summary)
    suggested = suggest_packages(ref, config_summary)

    return {
        "image": ref,
        "id": (info.get("Id") or "")[:19],
        "size": info.get("Size") or 0,
        "os": info.get("Os") or "",
        "arch": info.get("Architecture") or "",
        "config": config_summary,
        "distro": distro,
        "suggested_packages": suggested,
        "pull_log": pull_log.strip()[-800:] if pull_log else "",
        "history_head": "\n".join((hist or "").splitlines()[:12]),
    }


def _docker_login(host: str, user: str, pwd: str) -> None:
    try:
        subprocess.run(["docker", "login", host, "-u", user, "--password-stdin"],
                       input=pwd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        pass
