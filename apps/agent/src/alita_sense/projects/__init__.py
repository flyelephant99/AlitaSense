"""Project Registry · M6 Phase 1.

Project = 本体 + R2RML + OBAC + few-shot + 业务别名 一整套配置。
一个 AlitaSense 实例可挂载多个项目，通过 project_id 路由。

v1 实现：扫描 `projects/` 目录下所有含 `project.yaml` 的子目录。
v2 升级：支持 .alita 压缩包上传 / 热加载。
"""

from .registry import (
    ProjectManifest,
    ProjectRegistry,
    get_registry,
)

__all__ = ["ProjectManifest", "ProjectRegistry", "get_registry"]
