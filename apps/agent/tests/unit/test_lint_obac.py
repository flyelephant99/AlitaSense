"""M-OBAC2.1 · lint_obac.py 单测。

覆盖：
  - schema 正常通过
  - 链式失活检测（DEP-001）
  - 不可达检测（REACH-001 INFO，不阻断）
  - 子属性闭包正确
  - policy_fingerprint 稳定性（同输入同输出）
  - deny_rules schema 校验
  - 真实 YAML 端到端 0 ERROR
"""

from __future__ import annotations

import importlib.util
import sys
import textwrap
from pathlib import Path

import pytest

# lint_obac.py 在 apps/agent/scripts/，不是 package；动态加载
SCRIPT = (
    Path(__file__).resolve().parents[2] / "scripts" / "lint_obac.py"
)
spec = importlib.util.spec_from_file_location("lint_obac", SCRIPT)
assert spec and spec.loader
lint_obac = importlib.util.module_from_spec(spec)
sys.modules["lint_obac"] = lint_obac
spec.loader.exec_module(lint_obac)

REAL_YAML = (
    Path(__file__).resolve().parents[4] / "tests" / "obac_predicate_functions_builtin_v3.yaml"
)


# ============================================================================
# Helpers
# ============================================================================


def _write_yaml(tmp: Path, body: str) -> Path:
    p = tmp / "obac.yaml"
    p.write_text(textwrap.dedent(body).lstrip(), "utf-8")
    return p


MIN_HEADER = """
spec_id: TEST
spec_version: v0.1
generated_at: '2026-05-09'
namespace: http://test.example/#
"""


# ============================================================================
# 链式失活
# ============================================================================


def test_chain_alive_detects_inactive_reference(tmp_path: Path) -> None:
    yaml_text = MIN_HEADER + """
predicate_functions:
  - id: L2-X
    name: dependsOnX
    layer: L2
    syntax: owl_axiom
    status: disabled
    source_code: |
      ObjectPropertyDomain( :dependsOnX :Foo )
  - id: L4-X
    name: canFoo
    layer: L4
    syntax: owl_swrl
    status: active
    source_code: |
      dependsOnX(?p, ?r) -> canFoo(?p, ?r)
"""
    yaml_path = _write_yaml(tmp_path, yaml_text)
    library = lint_obac.load_obac_library(yaml_path)
    findings = lint_obac.check_chain_alive(library)
    codes = [f.code for f in findings]
    assert "DEP-001" in codes
    msg = next(f.message for f in findings if f.code == "DEP-001")
    assert "L4-X" in msg and "L2-X" in msg


def test_chain_alive_passes_when_all_active(tmp_path: Path) -> None:
    yaml_text = MIN_HEADER + """
predicate_functions:
  - id: L2-Y
    name: dependsOnY
    layer: L2
    syntax: owl_axiom
    status: active
    source_code: |
      ObjectPropertyDomain( :dependsOnY :Foo )
  - id: L4-Y
    name: canBar
    layer: L4
    syntax: owl_swrl
    status: active
    source_code: |
      dependsOnY(?p, ?r) -> canBar(?p, ?r)
"""
    yaml_path = _write_yaml(tmp_path, yaml_text)
    library = lint_obac.load_obac_library(yaml_path)
    findings = lint_obac.check_chain_alive(library)
    assert all(f.code != "DEP-001" for f in findings)


# ============================================================================
# 不可达
# ============================================================================


def test_reachability_flags_orphan_l2(tmp_path: Path) -> None:
    yaml_text = MIN_HEADER + """
predicate_functions:
  - id: L2-O
    name: orphanProp
    layer: L2
    syntax: owl_axiom
    status: active
    source_code: |
      ObjectPropertyDomain( :orphanProp :Foo )
  - id: L2-U
    name: usedProp
    layer: L2
    syntax: owl_axiom
    status: active
    source_code: |
      ObjectPropertyDomain( :usedProp :Foo )
  - id: L4-O
    name: canBaz
    layer: L4
    syntax: owl_swrl
    status: active
    source_code: |
      usedProp(?p, ?r) -> canBaz(?p, ?r)
"""
    yaml_path = _write_yaml(tmp_path, yaml_text)
    library = lint_obac.load_obac_library(yaml_path)
    findings = lint_obac.check_reachability(library)
    msgs = [f.message for f in findings if f.code == "REACH-001"]
    assert any("orphanProp" in m for m in msgs)
    assert all("usedProp" not in m for m in msgs)


# ============================================================================
# 子属性闭包
# ============================================================================


def test_subprop_closure_transitive(tmp_path: Path) -> None:
    yaml_text = MIN_HEADER + """
predicate_functions:
  - id: L4-A
    name: canA
    layer: L4
    syntax: owl_swrl
    status: active
    source_code: |
      isOwnerOf(?p, ?r) -> canA(?p, ?r)
  - id: L4-B
    name: canB
    layer: L4
    syntax: owl_swrl
    status: active
    source_code: |
      isOwnerOf(?p, ?r) -> canB(?p, ?r)
      SubObjectPropertyOf( :canB :canA )
  - id: L4-C
    name: canC
    layer: L4
    syntax: owl_swrl
    status: active
    source_code: |
      isOwnerOf(?p, ?r) -> canC(?p, ?r)
      SubObjectPropertyOf( :canC :canB )
"""
    yaml_path = _write_yaml(tmp_path, yaml_text)
    library = lint_obac.load_obac_library(yaml_path)
    closure = lint_obac.compute_subprop_closure(library)
    assert closure["canB"] == ["canA"]
    assert closure["canC"] == ["canA", "canB"]


# ============================================================================
# Deny rules
# ============================================================================


def test_deny_rule_missing_field_flagged() -> None:
    bad = [{"id": "DENY-X", "summary": "no applies_to", "rule": "..."}]
    findings = lint_obac.check_deny_rules(bad)
    codes = [f.code for f in findings]
    assert "DENY-001" in codes


def test_deny_rule_duplicate_id_flagged() -> None:
    dup = [
        {"id": "DENY-X", "summary": "a", "applies_to": "canView", "rule": "..."},
        {"id": "DENY-X", "summary": "b", "applies_to": "canEdit", "rule": "..."},
    ]
    findings = lint_obac.check_deny_rules(dup)
    codes = [f.code for f in findings]
    assert "DENY-002" in codes


def test_deny_rule_well_formed_passes() -> None:
    ok = [
        {"id": "DENY-OK", "summary": "good", "applies_to": "canView", "rule": "..."}
    ]
    assert lint_obac.check_deny_rules(ok) == []


# ============================================================================
# Fingerprint 稳定性
# ============================================================================


def test_fingerprint_deterministic(tmp_path: Path) -> None:
    """同一 YAML 跑两次 → 同一指纹。"""
    yaml_text = MIN_HEADER + """
predicate_functions:
  - id: L4-Z
    name: canZ
    layer: L4
    syntax: owl_swrl
    status: active
    source_code: |
      isOwnerOf(?p, ?r) -> canZ(?p, ?r)
"""
    yaml_path = _write_yaml(tmp_path, yaml_text)
    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    rc1 = lint_obac.main.__wrapped__ if hasattr(lint_obac.main, "__wrapped__") else None
    # 直接调底层逻辑（避免 sys.argv 折腾）
    import sys as _sys

    saved = _sys.argv
    try:
        _sys.argv = [
            "lint_obac.py",
            "--yaml",
            str(yaml_path),
            "--out-dir",
            str(out1),
        ]
        lint_obac.main()
        _sys.argv = [
            "lint_obac.py",
            "--yaml",
            str(yaml_path),
            "--out-dir",
            str(out2),
        ]
        lint_obac.main()
    finally:
        _sys.argv = saved

    fp1 = (out1 / "policy_fingerprint.txt").read_text("utf-8").strip()
    fp2 = (out2 / "policy_fingerprint.txt").read_text("utf-8").strip()
    assert fp1 == fp2 and fp1.startswith("sha256:")


# ============================================================================
# 真实 YAML 端到端
# ============================================================================


@pytest.mark.skipif(not REAL_YAML.exists(), reason="real OBAC YAML not present")
def test_real_yaml_zero_errors(tmp_path: Path) -> None:
    """真实 v3.1 YAML 必须 lint 0 ERROR（WARN/INFO 允许）。"""
    library = lint_obac.load_obac_library(REAL_YAML)
    findings: list[lint_obac.LintFinding] = []
    findings += lint_obac.check_swrl_parse(library)
    findings += lint_obac.check_chain_alive(library)
    findings += lint_obac.check_reachability(library)
    errors = [f for f in findings if f.severity == "ERROR"]
    assert errors == [], f"unexpected ERRORs: {errors}"


@pytest.mark.skipif(not REAL_YAML.exists(), reason="real OBAC YAML not present")
def test_real_yaml_subprop_closure_includes_v2_verbs() -> None:
    """v2 active 动词的子属性链应该都被 closure 捕到。"""
    library = lint_obac.load_obac_library(REAL_YAML)
    closure = lint_obac.compute_subprop_closure(library)
    # canEdit ⊆ canView, canDelete ⊆ canEdit ⊆ canView, canExport ⊆ canView, canSubscribe ⊆ canView
    assert "canView" in closure.get("canEdit", [])
    assert set(closure.get("canDelete", [])) >= {"canEdit", "canView"}
    assert "canView" in closure.get("canExport", [])
    assert "canView" in closure.get("canSubscribe", [])
