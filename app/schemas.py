"""API 请求体模型（pydantic v2）。"""
from typing import Literal, Optional

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=128)


class PasswordChangeIn(BaseModel):
    old_password: str = Field(max_length=128)
    new_password: str = Field(min_length=6, max_length=64)


class PasswordResetIn(BaseModel):
    new_password: str = Field(min_length=6, max_length=64)


class UserCreateIn(BaseModel):
    username: str = Field(min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_.\-]+$")
    password: str = Field(min_length=6, max_length=64)
    role: Literal["admin", "user"] = "user"


class UserPatchIn(BaseModel):
    role: Optional[Literal["admin", "user"]] = None
    enabled: Optional[bool] = None


class BuildSpecIn(BaseModel):
    """构建规格：宽松类型 + 在 builder.clean_spec 中做逐字段严格校验。

    mode=form       → 按表单字段自动生成 Dockerfile
    mode=dockerfile → 直接使用 dockerfile 字段内容（自定义 Dockerfile）
    """

    mode: Literal["form", "dockerfile"] = "form"
    dockerfile: str = ""
    repo: str = Field(max_length=200)
    tag: str = Field(default="latest", max_length=140)
    base_image: str = Field(default="", max_length=250)
    packages: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    ports: list[int] = Field(default_factory=list)
    entrypoint: list[str] = Field(default_factory=list)
    cmd: list[str] = Field(default_factory=list)
    workdir: str = Field(default="", max_length=200)
    user: str = Field(default="", max_length=100)
    labels: dict[str, str] = Field(default_factory=dict)
    push: bool = True


class SettingsIn(BaseModel):
    """对外地址设置：None 表示不修改，空串表示清除。"""

    registry_addr: Optional[str] = None
    platform_url: Optional[str] = None
    ui_url: Optional[str] = None


class StorageIn(BaseModel):
    """Registry 存储后端设置。"""

    backend: Literal["filesystem", "s3"] = "filesystem"
    transfer: Literal["relay", "direct"] = "relay"
    s3: Optional[dict] = None
