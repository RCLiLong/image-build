"""构建引擎：校验规格 → 生成 Dockerfile → docker build → docker push → 记录日志。"""
import json
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import HTTPException

from . import config, db

PROCS: dict[int, subprocess.Popen] = {}
PROCS_LOCK = threading.RLock()
_executor: ThreadPoolExecutor | None = None


def init_executor() -> None:
    global _executor
    _executor = ThreadPoolExecutor(
        max_workers=max(1, config.MAX_WORKERS), thread_name_prefix="wolfi-build"
    )


# ---------------------------------------------------------------------------
# 规格校验
# ---------------------------------------------------------------------------
def _fail(msg: str):
    raise HTTPException(status_code=422, detail=msg)


def _rx(value, pattern: str, msg: str, max_len: int = 200) -> str:
    if not isinstance(value, str):
        _fail(msg)
    if not value:
        _fail(msg)
    if len(value) > max_len or not re.fullmatch(pattern, value):
        _fail(msg)
    return value


def clean_spec(spec) -> dict:
    """严格校验并归一化构建规格，返回安全 dict。"""
    mode = getattr(spec, "mode", "form") or "form"
    if mode not in ("form", "dockerfile"):
        _fail("构建模式只能是 form 或 dockerfile")

    repo = _rx(
        spec.repo.strip().lower(),
        r"[a-z0-9]+([._/-][a-z0-9]+)*",
        "镜像仓库地址格式不正确（仅限小写字母、数字、. _ / -，且不能以分隔符开头/结尾）",
        128,
    )
    tag = _rx(
        spec.tag.strip(), r"[A-Za-z0-9_][A-Za-z0-9._-]{0,127}",
        "镜像 tag 格式不正确（字母数字开头，可含 . _ -）", 128,
    )

    if mode == "dockerfile":
        return _clean_dockerfile_spec(spec, repo, tag)

    base = _rx(
        spec.base_image.strip(), r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}",
        "基础镜像地址格式不正确", 200,
    )

    packages: list[str] = []
    seen = set()
    for p in spec.packages:
        p = p.strip()
        if not p:
            continue
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]{0,99}", p):
            _fail(f"包名格式不正确：{p!r}")
        if p not in seen:
            seen.add(p)
            packages.append(p)
    if len(packages) > config.MAX_PACKAGES:
        _fail(f"最多只能选择 {config.MAX_PACKAGES} 个软件包")

    env: dict[str, str] = {}
    for k, v in list(spec.env.items())[: config.MAX_ENV_VARS + 1]:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", k or ""):
            _fail(f"环境变量名格式不正确：{k!r}")
        if not isinstance(v, str) or len(v) > 500 or any(ord(c) < 32 for c in v):
            _fail(f"环境变量 {k} 的值不合法（不能超过 500 字符或包含控制字符）")
        env[k] = v
    if len(env) > config.MAX_ENV_VARS:
        _fail(f"环境变量最多 {config.MAX_ENV_VARS} 个")

    ports: list[int] = []
    for p in spec.ports:
        if not isinstance(p, int) or not (1 <= p <= 65535):
            _fail(f"端口不合法：{p}（应为 1-65535 的数字）")
        if p not in ports:
            ports.append(p)
    if len(ports) > config.MAX_PORTS:
        _fail(f"最多暴露 {config.MAX_PORTS} 个端口")

    def _tokens(values: list[str], what: str) -> list[str]:
        out = []
        for t in values:
            t = t.strip()
            if not t:
                continue
            if len(t) > 200 or re.search(r'[\s"\\]', t):
                _fail(f"{what} 参数不合法：{t!r}（多个参数请用空格分隔后再提交）")
            out.append(t)
        if len(out) > 50:
            _fail(f"{what} 最多 50 个参数")
        return out

    entrypoint = _tokens(spec.entrypoint, "入口命令 (entrypoint)")
    cmd = _tokens(spec.cmd, "启动参数 (cmd)")

    workdir = ""
    if spec.workdir.strip():
        workdir = _rx(spec.workdir.strip(), r"[A-Za-z0-9@._/-]{1,200}",
                      "工作目录路径格式不正确", 200)

    user = ""
    if spec.user.strip():
        user = _rx(spec.user.strip(), r"[a-zA-Z0-9._:-]{1,100}",
                   "运行用户格式不正确（例如 65532:65532）", 100)

    labels: dict[str, str] = {}
    for k, v in list(spec.labels.items())[: config.MAX_LABELS + 1]:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}", k or ""):
            _fail(f"镜像标签(label)键格式不正确：{k!r}")
        if not isinstance(v, str) or len(v) > 200 or any(ord(c) < 32 for c in v):
            _fail(f"label {k} 的值不合法")
        labels[k] = v
    if len(labels) > config.MAX_LABELS:
        _fail(f"label 最多 {config.MAX_LABELS} 个")

    return {
        "mode": "form",
        "repo": repo, "tag": tag, "base_image": base, "packages": packages,
        "env": env, "ports": ports, "entrypoint": entrypoint, "cmd": cmd,
        "workdir": workdir, "user": user, "labels": labels, "push": bool(spec.push),
    }


def _clean_dockerfile_spec(spec, repo: str, tag: str) -> dict:
    """自定义 Dockerfile 模式的校验。"""
    text = (spec.dockerfile or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        _fail("自定义 Dockerfile 不能为空")
    if len(text) > config.MAX_DOCKERFILE_CHARS:
        _fail(f"Dockerfile 过大（上限 {config.MAX_DOCKERFILE_CHARS // 1024} KB）")
    if any(ord(c) < 9 for c in text):
        _fail("Dockerfile 中不能包含控制字符")

    # 第一条指令必须是 FROM（允许前导注释与空行）
    first_instr = ""
    for raw in text.split("\n"):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        first_instr = line.upper()
        break
    if not first_instr.startswith("FROM"):
        _fail("自定义 Dockerfile 的第一条指令必须是 FROM")

    return {
        "mode": "dockerfile",
        "dockerfile": text,
        "repo": repo, "tag": tag, "base_image": "", "packages": [],
        "env": {}, "ports": [], "entrypoint": [], "cmd": [],
        "workdir": "", "user": "", "labels": {}, "push": bool(spec.push),
    }


# ---------------------------------------------------------------------------
# Dockerfile 生成
# ---------------------------------------------------------------------------
def _esc(value: str) -> str:
    """Dockerfile 双引号字符串转义（反斜杠、引号、$ 插值）。"""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$") + '"'


def generate_dockerfile(spec: dict, ts: str) -> str:
    lines: list[str] = [
        f"# 由 Wolfi Image Builder 生成 · {ts} UTC",
        f"# 基础镜像: {spec['base_image']}",
        "FROM " + spec["base_image"],
    ]

    pkgs = spec["packages"]
    if pkgs:
        lines += ["", "# --- 安装 Wolfi 系统组件 (packages.wolfi.dev) ---"]
        if len(pkgs) <= 5:
            lines.append("RUN apk add --no-cache " + " ".join(pkgs))
        else:
            lines.append("RUN apk add --no-cache \\")
            body = [f"    {p} \\" for p in pkgs[:-1]] + [f"    {pkgs[-1]}"]
            lines += body

    if spec["env"]:
        lines += ["", "# --- 环境变量 ---"]
        lines += [f"ENV {k}={_esc(v)}" for k, v in spec["env"].items()]

    if spec["labels"]:
        lines += ["", "# --- 镜像标签 ---"]
        lines += [f"LABEL {k}={_esc(v)}" for k, v in spec["labels"].items()]

    if spec["workdir"]:
        lines += ["", "WORKDIR " + spec["workdir"]]

    if spec["user"]:
        lines += ["", "# --- 以非特权身份运行 ---", "USER " + spec["user"]]

    if spec["ports"]:
        lines += ["", "# --- 声明端口 ---"]
        lines.append("EXPOSE " + " ".join(str(p) for p in spec["ports"]))

    if spec["entrypoint"]:
        lines += ["", "ENTRYPOINT " + json.dumps(spec["entrypoint"])]
    if spec["cmd"]:
        lines += ["CMD " + json.dumps(spec["cmd"])]

    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 构建执行
# ---------------------------------------------------------------------------
class _LogWriter:
    """内存缓冲 + 节流落库。"""

    def __init__(self, build_id: int):
        self.build_id = build_id
        self.parts: list[str] = []
        self.lock = threading.Lock()
        self.last_flush = 0.0

    def add(self, line: str) -> None:
        with self.lock:
            self.parts.append(line + "\n")
            now = time.time()
            if now - self.last_flush > 1.0:
                self._flush_locked(now)

    def _flush_locked(self, now: float) -> None:
        self.last_flush = now
        text = "".join(self.parts)
        if len(text) > config.LOG_MAX_CHARS:
            head = text[:80000]
            tail = text[-250000:]
            text = head + "\n…（日志过长，中间部分已截断）…\n" + tail
        db.execute("UPDATE builds SET log=? WHERE id=?", (text, self.build_id))

    def flush(self) -> None:
        with self.lock:
            self._flush_locked(time.time())


def _clip_err(msg: str) -> str:
    return msg[:500]


def _canceled(build_id: int) -> bool:
    row = db.query_one("SELECT status FROM builds WHERE id=?", (build_id,))
    return row is not None and row["status"] == "canceled"


def _docker_login_host(host: str, username: str, password: str, writer) -> bool:
    """docker login 到指定仓库（外部第三方仓库 / 内部 registry 通用）。"""
    try:
        proc = subprocess.run(
            ["docker", "login", host, "-u", username, "--password-stdin"],
            input=password, capture_output=True, text=True, timeout=90,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[:200]
            writer.add(f"[!] 登录仓库 {host} 失败：{detail}")
            return False
        writer.add(f"[i] 已登录镜像仓库：{host}")
        return True
    except (OSError, subprocess.TimeoutExpired) as e:  # noqa: BLE001
        writer.add(f"[!] 登录仓库 {host} 异常：{e}")
        return False


def _service_login(push_addr: str, writer) -> None:
    """用内置服务账号登录 registry（拉取鉴权开启后推送也需要登录）。"""
    pwd = db.get_setting(db.SERVICE_PASS_KEY)
    if not pwd:
        return
    _docker_login_host(push_addr, db.SERVICE_USER, pwd, writer)


def _service_logout(push_addr: str) -> None:
    try:
        subprocess.run(["docker", "logout", push_addr],
                       capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        pass


def run_build(build_id: int) -> None:
    row = db.query_one("SELECT * FROM builds WHERE id=?", (build_id,))
    if row is None:
        return
    if row["status"] == "canceled":
        return  # 排队期间已被取消

    spec = json.loads(row["spec"])
    ts = db.now()
    if spec.get("mode") == "dockerfile":
        df_text = spec.get("dockerfile") or ""
    else:
        df_text = generate_dockerfile(spec, ts)
    db.execute(
        "UPDATE builds SET status='running', started_at=?, dockerfile=? WHERE id=?",
        (ts, df_text, build_id),
    )

    ctx = config.BUILDS_DIR / str(build_id)
    ctx.mkdir(parents=True, exist_ok=True)
    df_path = ctx / "Dockerfile"
    df_path.write_text(df_text, encoding="utf-8")

    writer = _LogWriter(build_id)

    def set_status(status: str, error: str | None = None) -> None:
        db.execute(
            "UPDATE builds SET status=?, error=?, finished_at=? WHERE id=?",
            (status, error, db.now(), build_id),
        )

    def set_push(status: str) -> None:
        db.execute("UPDATE builds SET push_status=? WHERE id=?", (status, build_id))

    def fail(error: str) -> None:
        writer.add(f"\n[x] 构建失败：{error}")
        set_status("failed", _clip_err(error))
        writer.flush()

    full_tag = (
        f"{db.effective_registry_addr()}/{spec['repo']}:{spec['tag']}"
        if spec["push"] else f"{spec['repo']}:{spec['tag']}"
    )

    try:
        writer.add(f"[i] 镜像：{full_tag}")
        if spec.get("mode") == "dockerfile":
            writer.add("[i] 使用自定义 Dockerfile")
        else:
            writer.add(f"[i] 基础镜像：{spec['base_image']}")
            writer.add(f"[i] 组件：{', '.join(spec['packages']) if spec['packages'] else '（无）'}")
        # 第三方镜像仓库凭据：拉取/构建外部基础镜像前先登录
        for host, user, pwd in db.get_external_registries():
            _docker_login_host(host, user, pwd, writer)
        writer.add("")

        # ---------- docker build ----------
        # 不传 --progress：无 buildx 的宿主（legacy builder）不支持该 flag；
        # 有 BuildKit 的宿主在非 TTY 管道下也默认输出 plain 日志，两种引擎都兼容。
        cmd = ["docker", "build", "-t", full_tag, "-f", str(df_path), str(ctx)]
        writer.add("$ " + " ".join(cmd))
        timed_out = threading.Event()

        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, cwd=str(ctx),
            )
        except FileNotFoundError:
            fail("未找到 docker CLI。请确认容器内已安装 docker-cli 且挂载了 /var/run/docker.sock")
            return

        with PROCS_LOCK:
            PROCS[build_id] = proc

        def _timeout_kill():
            if not timed_out.is_set():
                timed_out.set()
                try:
                    proc.kill()
                except OSError:
                    pass

        timer = threading.Timer(config.BUILD_TIMEOUT, _timeout_kill)
        timer.daemon = True
        timer.start()

        assert proc.stdout is not None
        for raw in proc.stdout:
            writer.add(raw.rstrip("\n"))
            # 用户取消 → 进程已被 kill，读完后自然退出
            if timed_out.is_set():
                break
        proc.wait()
        timer.cancel()
        with PROCS_LOCK:
            PROCS.pop(build_id, None)

        if timed_out.is_set():
            fail(f"构建超时（超过 {config.BUILD_TIMEOUT} 秒），进程已被终止")
            return
        if proc.returncode != 0:
            if _canceled(build_id):
                return  # 用户已取消，保持 canceled 状态
            fail(f"docker build 失败（退出码 {proc.returncode}），请检查上方日志")
            return

        writer.add("")
        writer.add("[✓] 镜像构建成功")

        # ---------- docker push（失败自动重试一次）----------
        if not spec["push"]:
            set_push("skipped")
            writer.add("[i] 未启用推送（镜像保留在构建机本地）")
        else:
            set_push("pushing")
            # 拉取鉴权开启时，推送同样需要登录：用内置服务账号
            push_addr = db.effective_registry_addr()
            _service_login(push_addr, writer)
            push_cmd = ["docker", "push", full_tag]

            def _run_push() -> int:
                writer.add("$ " + " ".join(push_cmd))
                proc_ = subprocess.Popen(
                    push_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, bufsize=1,
                )
                with PROCS_LOCK:
                    PROCS[build_id] = proc_
                assert proc_.stdout is not None
                for raw in proc_.stdout:
                    writer.add(raw.rstrip("\n"))
                proc_.wait()
                with PROCS_LOCK:
                    PROCS.pop(build_id, None)
                return proc_.returncode

            try:
                rc = _run_push()
                # 多架构 index / 网络抖动等偶发失败：重试一次通常可恢复
                if rc != 0 and not _canceled(build_id):
                    writer.add("[i] 推送失败，5 秒后重试一次…")
                    time.sleep(5)
                    rc = _run_push()
                if rc == 0:
                    set_push("ok")
                    writer.add(f"[✓] 已推送到 Registry：{full_tag}")
                else:
                    set_push("failed")
                    writer.add(
                        f"[!] 推送失败（退出码 {rc}）。"
                        f"镜像仍保留在构建机本地，可排查后手动推送：docker push {full_tag}"
                    )
            except FileNotFoundError:
                set_push("failed")
                writer.add("[!] 推送失败：未找到 docker CLI")
            finally:
                _service_logout(push_addr)

        if _canceled(build_id):
            return  # 推送期间被取消
        set_status("success", None)
        writer.flush()

    except Exception as e:  # noqa: BLE001
        fail(f"构建引擎异常：{type(e).__name__}: {e}")
    finally:
        with PROCS_LOCK:
            PROCS.pop(build_id, None)
        writer.flush()


def submit_build(build_id: int) -> None:
    assert _executor is not None, "executor 未初始化"
    _executor.submit(run_build, build_id)


def cancel_build(build_id: int) -> bool:
    """取消进行中的构建。返回是否成功发起取消。"""
    row = db.query_one("SELECT status FROM builds WHERE id=?", (build_id,))
    if row is None or row["status"] not in ("queued", "running"):
        return False
    with PROCS_LOCK:
        proc = PROCS.get(build_id)
    if proc is not None:
        try:
            proc.kill()
        except OSError:
            pass
    db.execute(
        "UPDATE builds SET status='canceled', error='已被用户取消', finished_at=? WHERE id=?",
        (db.now(), build_id),
    )
    return True
