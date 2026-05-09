"""AlitaSense SDK · Hello World.

演示其他智能体如何用 SDK 接入 AlitaSense 底座。

运行:
  pip install -e apps/sdk-python  # 第一次安装
  python apps/sdk-python/examples/hello.py
"""

from alita_sense_sdk import Client, AlitaSenseError


def main() -> None:
    with Client(base_url="http://localhost:8800") as client:
        info = client.server_info()
        print(f"Server: {info['server']} v{info['version']} ({info['protocol']})")
        print(f"Available tools: {', '.join(info['tools'])}")
        print()

        # 1. 列项目
        projects = client.list_projects()
        print(f"=== 可用项目 ({len(projects)}) ===")
        for p in projects:
            mark = "★" if p.is_default else " "
            print(f"  {mark} [{p.id}] {p.name} v{p.version}")
            print(f"      caps={p.capabilities} stats={p.stats}")
        print()

        # 2. 选默认项目
        default = next((p for p in projects if p.is_default), projects[0])
        print(f"=== 项目详情: {default.id} ===")
        detail = client.describe_project(default.id)
        if detail.ontology_summary:
            classes = detail.ontology_summary.get("classes", [])
            print(f"  本体类 ({len(classes)} 个，前 5):")
            for c in classes[:5]:
                print(f"    - {c.get('label')} ({c.get('standard_name')})")
        print()

        # 3. 权限预检查
        print(f"=== 权限预检查 ===")
        for username in ("user_admin", "user_finance"):
            try:
                perm = client.check_permission(default.id, username, "lx:Enterprise")
                print(
                    f"  {username:14s} allowed={perm.allowed!s:5s} "
                    f"role={perm.user.get('role')} mode={perm.user.get('scope_mode')}"
                )
            except AlitaSenseError as e:
                print(f"  {username:14s} error={e}")
        print()

        # 4. 自然语言问数（注：需 MySQL 可达）
        print(f"=== 自然语言问数 ===")
        try:
            result = client.ask(default.id, "蓝象的注册资本是多少？")
            if result.ok:
                print(f"  Answer: {result.answer or '(无对话回答；走 DATA 路径)'}")
                print(f"  SPARQL: {result.sparql[:100]}...")
                print(f"  Rows: {result.row_count}; Elapsed: {result.elapsed_ms}ms")
                print(f"  Chain: {' → '.join(s.kind for s in result.chain)}")
            else:
                print(f"  ❌ ask failed: {result.error}")
        except AlitaSenseError as e:
            print(f"  ❌ {e}")


if __name__ == "__main__":
    main()
