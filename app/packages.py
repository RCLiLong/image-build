"""Wolfi 软件包目录：加载官方源索引（16k+ 包）+ 常用推荐（中文标注）。"""
import json
import threading
from pathlib import Path

_dir = Path(__file__).parent

_PACKAGES: list[dict] = []  # [{"n": name, "d": desc}]
_BY_NAME: dict[str, dict] = {}
_CURATED: dict[str, dict] = {}  # name -> {"zh":..., "cat":...}
_CATS: dict[str, str] = {}
_LOCK = threading.Lock()
_LOADED = False


def load() -> None:
    """启动时加载一次（约 1.1MB JSON，内存搜索足够快）。"""
    global _PACKAGES, _BY_NAME, _CURATED, _CATS, _LOADED
    with _LOCK:
        if _LOADED:
            return
        data = json.loads((_dir / "packages_data.json").read_text(encoding="utf-8"))
        _PACKAGES = data["packages"]
        _BY_NAME = {p["n"]: p for p in _PACKAGES}
        cur = json.loads((_dir / "curated.json").read_text(encoding="utf-8"))
        _CURATED = cur["items"]
        _CATS = cur["cats"]
        _LOADED = True


def total() -> int:
    return len(_PACKAGES)


def exists(name: str) -> bool:
    """包是否真实存在于 Wolfi 官方源索引中。"""
    load()
    return name in _BY_NAME


def curated_list() -> list[dict]:
    """推荐组件（已验证存在于 Wolfi 源），按类别分组排序。"""
    cat_order = list(_CATS.keys())
    items = []
    for name, meta in _CURATED.items():
        pkg = _BY_NAME.get(name)
        items.append(
            {
                "name": name,
                "zh": meta["zh"],
                "cat": meta["cat"],
                "cat_zh": _CATS.get(meta["cat"], meta["cat"]),
                "desc": (pkg or {}).get("d", ""),
            }
        )
    items.sort(key=lambda x: (cat_order.index(x["cat"]), x["name"]))
    return items


def search(q: str, limit: int = 60) -> list[dict]:
    """按名称/描述搜索，带推荐加权。"""
    q = (q or "").strip().lower()
    if not q:
        return curated_list()[:limit]

    scored: list[tuple[float, str, dict]] = []
    qlen = len(q)
    for p in _PACKAGES:
        name = p["n"]
        score = 0.0
        nl = name.lower()
        if nl == q:
            score = 100.0
        elif nl.startswith(q):
            score = 80.0 - (len(nl) - qlen) * 0.01
        elif q in nl:
            score = 60.0 - (len(nl) - qlen) * 0.01
        elif q in (p.get("d") or "").lower():
            score = 30.0
        if score == 0.0:
            continue
        if name in _CURATED:
            score += 10.0
        # 短名称优先，排除文档/调试子包垫底
        if name.endswith(("-doc", "-dbg", "-dev", "-src")):
            score -= 15.0
        scored.append((score, name, p))

    scored.sort(key=lambda t: (-t[0], len(t[1]), t[1]))
    out = []
    for score, name, p in scored[:limit]:
        meta = _CURATED.get(name)
        out.append(
            {
                "name": name,
                "zh": (meta or {}).get("zh", ""),
                "cat": (meta or {}).get("cat", ""),
                "cat_zh": _CATS.get((meta or {}).get("cat", ""), ""),
                "desc": p.get("d", ""),
            }
        )
    return out
