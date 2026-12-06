"""应用配置：全部通过环境变量注入，未注入时使用安全默认值。"""
import os
import secrets
from pathlib import Path

APP_NAME = "Wolfi Image Builder"
APP_VERSION = "1.0.0"


def env(name: str, default: str) -> str:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


def _load_or_create_secret(data_dir: Path) -> str:
    """JWT 密钥：优先环境变量，否则首次启动生成并持久化到数据目录。"""
    secret_file = data_dir / ".jwt_secret"
    if secret_file.exists():
        saved = secret_file.read_text(encoding="utf-8").strip()
        if saved:
            return saved
    generated = secrets.token_hex(32)
    secret_file.write_text(generated, encoding="utf-8")
    try:
        secret_file.chmod(0o600)
    except OSError:
        pass
    return generated


DATA_DIR = Path(env("DATA_DIR", "/app/data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

BUILDS_DIR = DATA_DIR / "builds"
BUILDS_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "app.db"

# ---- 首次启动种子账号（仅在用户表为空时创建）----
ADMIN_USER = env("ADMIN_USER", "admin")
ADMIN_PASSWORD = env("ADMIN_PASSWORD", "admin123")
NORMAL_USER = env("NORMAL_USER", "user")
NORMAL_PASSWORD = env("NORMAL_PASSWORD", "user123")

# ---- 认证 ----
TOKEN_HOURS = float(env("TOKEN_HOURS", "24"))
JWT_SECRET = env("JWT_SECRET", "") or _load_or_create_secret(DATA_DIR)

# ---- Registry ----
REGISTRY_INTERNAL = env("REGISTRY_INTERNAL", "http://registry:5000").rstrip("/")
# 推送地址是 docker 守护进程解析的地址（构建机视角），
# 默认 localhost：FRONT_PORT=80 时直接可用；
# FRONT_PORT 非 80 → .env 里设 REGISTRY_PUSH_ADDR=localhost:<端口>。
# 管理员可在「平台设置」页用自有域名覆盖（存 DB，即时生效）。
REGISTRY_PUSH_ADDR = env("REGISTRY_PUSH_ADDR", "localhost").rstrip("/")
# Registry UI 展示地址；留空则前端自动使用 当前访问地址 + /ui/
REGISTRY_UI_URL = env("REGISTRY_UI_URL", "").rstrip("/")
# 平台内探测 Registry UI 容器是否启用（compose profile: ui）
REGISTRY_UI_INTERNAL = env("REGISTRY_UI_INTERNAL", "http://registry-ui:80").rstrip("/")

# ---- 平台托管的容器名（settings 页执行 docker restart 用）----
REGISTRY_CONTAINER = env("REGISTRY_CONTAINER", "wolfi-builder-registry")

# ---- 构建 ----
BUILD_TIMEOUT = int(env("BUILD_TIMEOUT", "1800"))  # 单次构建超时（秒）
MAX_WORKERS = int(env("MAX_WORKERS", "2"))  # 并行构建数
LOG_MAX_CHARS = int(env("LOG_MAX_CHARS", "400000"))  # 日志存储上限

MAX_PACKAGES = 100
MAX_ENV_VARS = 50
MAX_PORTS = 50
MAX_LABELS = 50
MAX_DOCKERFILE_CHARS = 65536
