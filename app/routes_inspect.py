"""镜像分析路由：模仿第三方镜像 → Wolfi 基础镜像。"""
from fastapi import APIRouter, Depends

from . import auth, inspect_image

router = APIRouter(prefix="/api/inspect", tags=["inspect"])


@router.post("")
def inspect(body: dict, user: dict = Depends(auth.get_current_user)):
    """分析一个镜像（必要时自动 pull），返回运行时配置 + 发行版探测 + Wolfi 包建议。"""
    return inspect_image.inspect_image(str(body.get("image") or ""))
