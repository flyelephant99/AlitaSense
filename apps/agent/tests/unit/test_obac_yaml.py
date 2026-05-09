"""M2.06 OBAC YAML Loader 测试。"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from alita_sense.obac.model import (
    OBACLibrary,
    OBACMetadata,
    PredicateFunction,
    VALID_LAYERS,
    VALID_SYNTAXES,
)
from alita_sense.obac.yaml_loader import (
    OBACYamlStats,
    load_obac_library,
    load_obac_yaml,
)

OBAC_PATH = Path(__file__).resolve().parents[4] / "tests" / "obac_predicate_functions_builtin_v3.yaml"


# ============================================================================
# 蓝象真实 YAML — 实测对齐
# ============================================================================

@pytest.mark.skipif(not OBAC_PATH.exists(), reason="OBAC YAML 用户输入文件未就位")
class TestRealOBAC:
    def test_load_returns_library(self, real_obac_library: OBACLibrary) -> None:
        assert isinstance(real_obac_library, OBACLibrary)

    def test_predicate_count(self, real_obac_library: OBACLibrary) -> None:
        # v3.1 (M-OBAC2.1): +L2-31 subscribesTo / +L2-32 hasSubscriptionScope / +L4-13 canSubscribe
        assert len(real_obac_library) == 65

    def test_layer_distribution(self, real_obac_library: OBACLibrary) -> None:
        """v3.1: L1 (10) + L2 (32) + L3 (10) + L4 (13) = 65。"""
        stats = real_obac_library.stats()
        assert stats["layer_L1"] == 10
        assert stats["layer_L2"] == 32
        assert stats["layer_L3"] == 10
        assert stats["layer_L4"] == 13
        assert stats["total"] == 65

    def test_syntax_distribution(self, real_obac_library: OBACLibrary) -> None:
        """v3.1: 41 owl_axiom + 24 owl_swrl = 65（+L2-31/L2-32 axiom, +L4-13 swrl）。"""
        stats = real_obac_library.stats()
        assert stats["syntax_owl_axiom"] == 41
        assert stats["syntax_owl_swrl"] == 24

    def test_metadata_extracted(self, real_obac_library: OBACLibrary) -> None:
        meta = real_obac_library.metadata
        assert meta.spec_id == "LX-OBAC-SPEC-001"
        assert meta.spec_version == "v3.1"
        assert meta.namespace == "http://lanxiang.com/obac/ontology/v1#"

    def test_namespace_property(self, real_obac_library: OBACLibrary) -> None:
        assert "lanxiang.com" in real_obac_library.namespace

    def test_l4_has_canview_canedit(self, real_obac_library: OBACLibrary) -> None:
        """spec §11.4.2 v1 必跑通的两条 L4 规则。"""
        assert real_obac_library.has("L4-01")
        assert real_obac_library.has("canView")
        canview = real_obac_library.by_name("canView")
        assert canview.layer == "L4"
        assert canview.is_swrl
        assert "isOwnerOf" in canview.source_code  # 规则体的关键 predicate
        assert "canView" in canview.source_code

        canedit = real_obac_library.by_name("canEdit")
        assert canedit.layer == "L4"
        assert canedit.is_swrl

    def test_l4_has_all_13_permission_verbs(self, real_obac_library: OBACLibrary) -> None:
        """v3.1: L4 应有 13 个 can* 动词（v3 12 + canSubscribe）。"""
        l4 = real_obac_library.by_layer("L4")
        assert len(l4) == 13
        names = {p.name for p in l4}
        expected_verbs = {
            "canView", "canEdit", "canCreate", "canDelete",
            "canApprove", "canReject", "canExport", "canShare",
            "canDelegate", "canAudit", "canAssign", "canArchive",
            "canSubscribe",  # v3.1 新增
        }
        assert expected_verbs <= names

    def test_l1_partOf_is_owl_axiom(self, real_obac_library: OBACLibrary) -> None:
        """L1-01 partOf 是 OWL transitive 公理（M2.06 不解析，留 raw text）。"""
        partof = real_obac_library.by_id("L1-01")
        assert partof.is_axiom
        assert "TransitiveObjectProperty" in partof.source_code

    def test_swrl_predicates_are_24(self, real_obac_library: OBACLibrary) -> None:
        # v3.1: +canSubscribe (L4-13)
        assert len(real_obac_library.swrl_predicates()) == 24

    def test_owl_axioms_are_41(self, real_obac_library: OBACLibrary) -> None:
        # v3.1: +subscribesTo (L2-31) + hasSubscriptionScope (L2-32)
        assert len(real_obac_library.owl_axioms()) == 41

    def test_active_disabled_distribution(self, real_obac_library: OBACLibrary) -> None:
        """v3.1 status × syntax 交叉（M-OBAC2.1 后）：
            active   × owl_axiom : 32   (+L2-17 +L2-19 +L2-31 +L2-32 vs v3)
            active   × owl_swrl  : 17   (+L3-09 +L4-03 +L4-07 +L4-09 +L4-10 +L4-13)
            disabled × owl_axiom : 9    (-L2-17 -L2-19)
            disabled × owl_swrl  : 7    (-L3-09 -L4-03 -L4-07 -L4-09 -L4-10)
            total active: 49 / 65
        """
        from collections import Counter
        ct = Counter((p.status, p.syntax) for p in real_obac_library)
        assert ct[("active", "owl_axiom")] == 32
        assert ct[("active", "owl_swrl")] == 17
        assert ct[("disabled", "owl_axiom")] == 9
        assert ct[("disabled", "owl_swrl")] == 7

        # v2 首批 active L4 必须 active
        for verb in ("canView", "canEdit", "canCreate", "canDelete",
                     "canExport", "canDelegate", "canAudit", "canSubscribe"):
            assert real_obac_library.by_name(verb).is_active, f"{verb} v2 必须 active"


# ============================================================================
# 合成 YAML — 错误处理
# ============================================================================

def _yaml_str(content: str) -> str:
    return textwrap.dedent(content)


def _write_yaml(tmp_path: Path, content: str) -> Path:
    p = tmp_path / "obac.yaml"
    p.write_text(_yaml_str(content), encoding="utf-8")
    return p


def test_load_minimal_valid_yaml(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, """
        spec_id: TEST-001
        spec_version: v0.1
        namespace: http://test.com/obac#
        predicate_functions:
          - id: T-01
            name: testPred
            layer: L1
            syntax: owl_axiom
            source_code: "TransitiveObjectProperty( :testPred )"
    """)
    lib = load_obac_library(p)
    assert len(lib) == 1
    assert lib.metadata.spec_id == "TEST-001"
    p1 = lib.by_id("T-01")
    assert p1.name == "testPred"


def test_load_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_obac_library(tmp_path / "nonexistent.yaml")


def test_load_root_not_mapping(tmp_path: Path) -> None:
    p = tmp_path / "bad.yaml"
    p.write_text("- this is a list root\n", encoding="utf-8")
    with pytest.raises(ValueError, match="root must be mapping"):
        load_obac_library(p)


def test_load_missing_predicate_functions(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "spec_id: X\nspec_version: v0\n")
    with pytest.raises(ValueError, match="predicate_functions section"):
        load_obac_library(p)


def test_load_missing_required_field(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, """
        predicate_functions:
          - id: X-01
            name: foo
            layer: L1
            # syntax missing
            source_code: "..."
    """)
    with pytest.raises(ValueError, match="missing required fields"):
        load_obac_library(p)


def test_load_invalid_layer(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, """
        predicate_functions:
          - id: X-01
            name: foo
            layer: L99
            syntax: owl_axiom
            source_code: "..."
    """)
    with pytest.raises(ValueError, match="invalid layer"):
        load_obac_library(p)


def test_load_invalid_syntax(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, """
        predicate_functions:
          - id: X-01
            name: foo
            layer: L1
            syntax: prolog
            source_code: "..."
    """)
    with pytest.raises(ValueError, match="invalid syntax"):
        load_obac_library(p)


def test_load_duplicate_ids_rejected(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, """
        predicate_functions:
          - id: DUP
            name: a
            layer: L1
            syntax: owl_axiom
            source_code: "x"
          - id: DUP
            name: b
            layer: L2
            syntax: owl_axiom
            source_code: "y"
    """)
    with pytest.raises(ValueError, match="duplicate predicate IDs"):
        load_obac_library(p)


# ============================================================================
# OBACLibrary 行为
# ============================================================================

def _mk_pred(id_: str, name: str = "x", layer: str = "L1", syntax: str = "owl_axiom",
             status: str = "active", source: str = "x") -> PredicateFunction:
    return PredicateFunction(
        id=id_, name=name, alias="", layer=layer, syntax=syntax,
        language="OWL2", version="1.0", status=status, entrypoint=f"lx:{name}",
        summary="", source_code=source, scopes=(),
    )


def _mk_lib(*preds: PredicateFunction) -> OBACLibrary:
    return OBACLibrary(
        predicates=list(preds),
        metadata=OBACMetadata(
            spec_id="t", spec_version="v0", generated_at="x",
            namespace="http://x/", source_doc="", changelog="",
        ),
    )


class TestLibraryBehavior:
    def test_by_id_lookup(self) -> None:
        lib = _mk_lib(_mk_pred("A-01", "foo"), _mk_pred("A-02", "bar"))
        assert lib.by_id("A-01").name == "foo"
        with pytest.raises(KeyError):
            lib.by_id("missing")

    def test_by_name_lookup(self) -> None:
        lib = _mk_lib(_mk_pred("A-01", "foo"))
        assert lib.by_name("foo").id == "A-01"
        with pytest.raises(KeyError):
            lib.by_name("nonexistent")

    def test_has_works_for_id_or_name(self) -> None:
        lib = _mk_lib(_mk_pred("A-01", "foo"))
        assert lib.has("A-01")
        assert lib.has("foo")
        assert not lib.has("X")

    def test_by_layer_filters(self) -> None:
        lib = _mk_lib(
            _mk_pred("L1-1", layer="L1"),
            _mk_pred("L4-1", name="canView", layer="L4", syntax="owl_swrl"),
            _mk_pred("L1-2", name="x2", layer="L1"),
        )
        assert len(lib.by_layer("L1")) == 2
        assert len(lib.by_layer("L4")) == 1

    def test_by_layer_invalid_raises(self) -> None:
        lib = _mk_lib()
        with pytest.raises(ValueError):
            lib.by_layer("L99")

    def test_swrl_vs_axiom(self) -> None:
        lib = _mk_lib(
            _mk_pred("A", syntax="owl_axiom"),
            _mk_pred("B", syntax="owl_swrl"),
            _mk_pred("C", syntax="owl_swrl"),
        )
        assert len(lib.swrl_predicates()) == 2
        assert len(lib.owl_axioms()) == 1

    def test_active_filter(self) -> None:
        lib = _mk_lib(
            _mk_pred("A", status="active"),
            _mk_pred("B", status="deprecated"),
            _mk_pred("C", status="active"),
        )
        assert len(lib.active()) == 2

    def test_permission_verbs_returns_l4(self) -> None:
        lib = _mk_lib(
            _mk_pred("L1", layer="L1"),
            _mk_pred("L4-1", name="canView", layer="L4", syntax="owl_swrl"),
            _mk_pred("L4-2", name="canEdit", layer="L4", syntax="owl_swrl"),
        )
        verbs = lib.permission_verbs()
        assert len(verbs) == 2
        assert {p.name for p in verbs} == {"canView", "canEdit"}

    def test_duplicate_id_ctor_rejects(self) -> None:
        with pytest.raises(ValueError, match="duplicate"):
            OBACLibrary(
                predicates=[_mk_pred("X"), _mk_pred("X")],
                metadata=OBACMetadata(spec_id="t", spec_version="v",
                                       generated_at="", namespace="",
                                       source_doc="", changelog=""),
            )

    def test_repr(self) -> None:
        lib = _mk_lib(
            _mk_pred("L1-A", layer="L1"),
            _mk_pred("L4-A", name="canView", layer="L4", syntax="owl_swrl"),
        )
        s = repr(lib)
        assert "OBACLibrary" in s
        assert "L1=1" in s
        assert "L4=1" in s


# ============================================================================
# PredicateFunction helpers
# ============================================================================

class TestPredicateFunction:
    def test_is_swrl_vs_is_axiom(self) -> None:
        a = _mk_pred("A", syntax="owl_axiom")
        b = _mk_pred("B", syntax="owl_swrl")
        assert a.is_axiom and not a.is_swrl
        assert b.is_swrl and not b.is_axiom

    def test_is_active(self) -> None:
        assert _mk_pred("A", status="active").is_active
        assert not _mk_pred("A", status="deprecated").is_active


# ============================================================================
# M1.03 兼容入口
# ============================================================================

@pytest.mark.skipif(not OBAC_PATH.exists(), reason="OBAC YAML 未就位")
def test_legacy_load_obac_yaml_still_works() -> None:
    """M1.03 老代码 + scripts/verify_inputs.py 用的入口仍工作。"""
    data, stats = load_obac_yaml(OBAC_PATH)
    assert isinstance(stats, OBACYamlStats)
    assert stats.predicate_count == 65  # v3.1 (M-OBAC2.1)
    assert "predicate_functions" in data
