"""Project Registry 实现。

扫描 `projects/` 目录，每个含 `project.yaml` 的子目录视为一个项目。
单例 `get_registry()` 在进程内复用；首次访问时 lazy 加载。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


# ─── Manifest ────────────────────────────────────────────────────────────────


@dataclass
class ProjectManifest:
    id: str
    name: str
    version: str
    description: str
    root: Path                          # 项目根目录（含 project.yaml）
    tbox_path: Path
    mapping_path: Path
    obac_path: Path | None
    fewshot_dir: Path | None
    aliases_path: Path | None
    default_source: str
    capabilities: list[str] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)
    maintainer: str = ""
    license: str = ""
    reference_ui: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_yaml(cls, manifest_path: Path) -> "ProjectManifest":
        """从 project.yaml 加载 manifest。"""
        if not manifest_path.exists():
            raise FileNotFoundError(f"manifest not found: {manifest_path}")
        data = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
        root = manifest_path.parent

        def resolve(rel: str | None) -> Path | None:
            if not rel:
                return None
            p = root / rel
            return p if p.exists() else None

        tbox = resolve(data.get("tbox"))
        mapping = resolve(data.get("mapping"))
        if tbox is None or mapping is None:
            raise ValueError(
                f"project '{data.get('id')}' missing required tbox/mapping (root={root})"
            )

        return cls(
            id=str(data.get("id") or root.name),
            name=str(data.get("name") or root.name),
            version=str(data.get("version") or "0.0.0"),
            description=str(data.get("description") or "").strip(),
            root=root,
            tbox_path=tbox,
            mapping_path=mapping,
            obac_path=resolve(data.get("obac")),
            fewshot_dir=resolve(data.get("fewshot_dir")),
            aliases_path=resolve(data.get("aliases")),
            default_source=str(data.get("default_source") or ""),
            capabilities=list(data.get("capabilities") or []),
            stats=dict(data.get("stats") or {}),
            maintainer=str(data.get("maintainer") or ""),
            license=str(data.get("license") or ""),
            reference_ui=dict(data.get("reference_ui") or {}),
        )


# ─── Registry ────────────────────────────────────────────────────────────────


class ProjectRegistry:
    """全局项目注册表 · 进程内单例。"""

    def __init__(self, projects_root: Path) -> None:
        self.projects_root = projects_root
        self._projects: dict[str, ProjectManifest] = {}
        self._loaded = False

    def reload(self) -> None:
        """扫描目录重新加载所有项目。"""
        self._projects.clear()
        if not self.projects_root.exists():
            self._loaded = True
            return
        for child in sorted(self.projects_root.iterdir()):
            if not child.is_dir():
                continue
            manifest_yaml = child / "project.yaml"
            if not manifest_yaml.exists():
                continue
            try:
                m = ProjectManifest.from_yaml(manifest_yaml)
                self._projects[m.id] = m
            except Exception as e:  # noqa: BLE001
                # 单个项目坏掉不影响其他
                print(f"[ProjectRegistry] failed to load {child}: {e}", flush=True)
        self._loaded = True

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self.reload()

    def list(self) -> list[ProjectManifest]:
        self._ensure_loaded()
        return list(self._projects.values())

    def get(self, project_id: str) -> ProjectManifest | None:
        self._ensure_loaded()
        return self._projects.get(project_id)

    def require(self, project_id: str) -> ProjectManifest:
        m = self.get(project_id)
        if m is None:
            raise KeyError(f"project '{project_id}' not found")
        return m

    def default(self) -> ProjectManifest | None:
        """v1: 返回第一个加载到的项目。v2: 用户可指定 default。"""
        items = self.list()
        return items[0] if items else None


# ─── Singleton ───────────────────────────────────────────────────────────────


def _resolve_projects_root() -> Path:
    """优先 env > docker > repo 路径。"""
    env = os.environ.get("ALITA_PROJECTS_ROOT")
    if env:
        return Path(env)
    docker = Path("/app/projects")
    if docker.exists():
        return docker
    here = Path(__file__).resolve()
    for n in range(3, 8):
        try:
            cand = here.parents[n] / "projects"
            if cand.exists():
                return cand
        except IndexError:
            break
    return docker


_registry: ProjectRegistry | None = None


def get_registry() -> ProjectRegistry:
    global _registry
    if _registry is None:
        _registry = ProjectRegistry(_resolve_projects_root())
    return _registry
