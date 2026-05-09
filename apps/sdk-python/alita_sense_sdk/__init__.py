"""AlitaSense Python SDK · v0.1.0

让其他智能体一行 import 即用 AlitaSense 底座的能力：
  · 列出所有项目（每个项目=本体+R2RML+OBAC 一整套）
  · 在指定项目内自然语言问数据
  · SPARQL 直查
  · OBAC 权限预检查

示例:

  from alita_sense_sdk import Client

  client = Client(base_url="http://localhost:8800")

  # 1. 选项目
  for p in client.list_projects():
      print(p.id, p.name, p.capabilities)

  # 2. 问数据
  result = client.ask(project_id="business", question="蓝象的注册资本是多少？")
  print(result.answer)
  for step in result.chain:
      print(f"  [{step.kind}] {step.title} ({step.elapsed_ms}ms)")

  # 3. 权限预检查
  perm = client.check_permission("business", "user_finance", "lx:Enterprise")
  if not perm.allowed:
      print(f"deny: {perm.reason}")
"""

from .client import AlitaSenseError, AsyncClient, Client
from .types import (
    AskResult,
    ChainStep,
    ClassSummary,
    PermissionResult,
    Project,
    ProjectDetail,
    SparqlResult,
)

__version__ = "0.1.0"
__all__ = [
    "Client",
    "AsyncClient",
    "AlitaSenseError",
    "Project",
    "ProjectDetail",
    "AskResult",
    "ChainStep",
    "ClassSummary",
    "PermissionResult",
    "SparqlResult",
]
