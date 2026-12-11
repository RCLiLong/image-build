"""构建相关路由：Wolfi 包目录搜索 + 构建任务 CRUD。"""
import json

from fastapi import APIRouter, Depends, HTTPException, Response

from . import auth, builder, config, db, packages
from .schemas import BuildSpecIn

router = APIRouter(prefix="/api", tags=["builds"])


# ---------- Wolfi 包目录 ----------
@router.get("/packages")
def search_packages(
    q: str = "",
    limit: int = 60,
    user: dict = Depends(auth.get_current_user),
):
    packages.load()
    return {
        "q": q,
        "total_index": packages.total(),
        "items": packages.search(q, limit=max(1, min(limit, 100))),
    }


@router.get("/packages/curated")
def get_curated(user: dict = Depends(auth.get_current_user)):
    packages.load()
    return {"items": packages.curated_list()}


# ---------- 构建任务 ----------
@router.post("/builds")
def create_build(spec: BuildSpecIn, user: dict = Depends(auth.get_current_user)):
    cleaned = builder.clean_spec(spec)
    build_id = db.execute(
        "INSERT INTO builds(user_id, username, repo, tag, base_image, packages, "
        "spec, status, push_status, log, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            user["id"], user["username"], cleaned["repo"], cleaned["tag"],
            cleaned["base_image"], json.dumps(cleaned["packages"]),
            json.dumps(cleaned, ensure_ascii=False),
            "queued", "waiting" if cleaned["push"] else "skipped",
            "[i] 已加入构建队列…\n", db.now(),
        ),
    )
    # 自定义 Dockerfile：自动记入该用户的历史，便于下次复用
    if cleaned.get("mode") == "dockerfile" and cleaned.get("dockerfile"):
        try:
            db.save_dockerfile_history(user["id"], user["username"],
                                       cleaned["repo"], cleaned["tag"],
                                       cleaned["dockerfile"])
        except Exception:  # noqa: BLE001  历史保存失败不应阻断构建
            pass
    builder.submit_build(build_id)
    return {"id": build_id, "repo": cleaned["repo"], "tag": cleaned["tag"]}


# ---------------------------------------------------------------------------
# 自定义 Dockerfile 历史（按用户隔离）
# ---------------------------------------------------------------------------
df_router = APIRouter(prefix="/api/dockerfiles", tags=["dockerfiles"])


@df_router.get("/history")
def df_history(limit: int = 20, user: dict = Depends(auth.get_current_user)):
    return {"items": db.list_dockerfile_history(user["id"], limit)}


@df_router.get("/history/{entry_id}")
def df_history_get(entry_id: int, user: dict = Depends(auth.get_current_user)):
    row = db.get_dockerfile_history(entry_id, user["id"])
    if row is None:
        raise HTTPException(status_code=404, detail="历史记录不存在")
    return row


@df_router.post("/history")
def df_history_save(body: dict, user: dict = Depends(auth.get_current_user)):
    content = str(body.get("content") or "")
    if not content.strip():
        raise HTTPException(status_code=422, detail="Dockerfile 内容不能为空")
    if len(content) > config.MAX_DOCKERFILE_CHARS:
        raise HTTPException(status_code=422, detail="Dockerfile 过大")
    entry_id = db.save_dockerfile_history(
        user["id"], user["username"],
        str(body.get("repo") or ""), str(body.get("tag") or ""), content,
    )
    return {"ok": True, "id": entry_id}


@df_router.delete("/history/{entry_id}")
def df_history_delete(entry_id: int, user: dict = Depends(auth.get_current_user)):
    if not db.delete_dockerfile_history(entry_id, user["id"]):
        raise HTTPException(status_code=404, detail="历史记录不存在")
    return {"ok": True}


def _load_build_or_forbid(build_id: int, user: dict) -> dict:
    row = db.query_one("SELECT * FROM builds WHERE id=?", (build_id,))
    if row is None:
        raise HTTPException(status_code=404, detail="构建记录不存在")
    if user["role"] != "admin" and row["user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="只能查看自己的构建记录")
    return row


def _build_public(row: dict) -> dict:
    return {
        "id": row["id"],
        "username": row["username"],
        "user_id": row["user_id"],
        "repo": row["repo"],
        "tag": row["tag"],
        "base_image": row["base_image"],
        "packages": json.loads(row["packages"]) if row.get("packages") else [],
        "status": row["status"],
        "push_status": row["push_status"],
        "error": row["error"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
    }


@router.get("/builds")
def list_builds(
    status: str = "",
    limit: int = 50,
    user: dict = Depends(auth.get_current_user),
):
    limit = max(1, min(limit, 200))
    where = ""
    params: tuple = ()
    if user["role"] != "admin":
        where = "WHERE user_id=?"
        params = (user["id"],)
    if status:
        where = (where + " AND status=?" if where else "WHERE status=?")
        params = params + (status,)
    rows = db.query(
        f"SELECT {db.BUILD_PUBLIC_COLS} FROM builds {where} "
        "ORDER BY id DESC LIMIT ?",
        params + (limit,),
    )
    return {"items": [_build_public(r) for r in rows]}


@router.get("/builds/{build_id}")
def get_build(build_id: int, user: dict = Depends(auth.get_current_user)):
    row = _load_build_or_forbid(build_id, user)
    out = _build_public(row)
    out["spec"] = json.loads(row["spec"])
    out["dockerfile"] = row["dockerfile"] or ""
    out["log"] = row["log"] or ""
    return out


@router.get("/builds/{build_id}/dockerfile")
def get_build_dockerfile(
    build_id: int, user: dict = Depends(auth.get_current_user)
):
    row = _load_build_or_forbid(build_id, user)
    if not row["dockerfile"]:
        raise HTTPException(status_code=404, detail="Dockerfile 尚未生成")
    return Response(
        content=row["dockerfile"],
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="Dockerfile-{build_id}"'},
    )


@router.post("/builds/{build_id}/cancel")
def cancel_build(build_id: int, user: dict = Depends(auth.get_current_user)):
    row = _load_build_or_forbid(build_id, user)
    if row["status"] not in ("queued", "running"):
        raise HTTPException(status_code=422, detail="该构建已结束，无法取消")
    ok = builder.cancel_build(build_id)
    return {"ok": ok, "message": "已取消构建" if ok else "构建刚刚已结束"}


@router.delete("/builds/{build_id}")
def delete_build(build_id: int, user: dict = Depends(auth.get_current_user)):
    row = _load_build_or_forbid(build_id, user)
    if row["status"] in ("queued", "running"):
        raise HTTPException(status_code=422, detail="构建进行中，请先取消再删除")
    db.execute("DELETE FROM builds WHERE id=?", (build_id,))
    return {"ok": True, "message": "构建记录已删除"}
