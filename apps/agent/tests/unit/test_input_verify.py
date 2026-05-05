"""M1.03 验证：用户输入文件可被加载。"""

from __future__ import annotations

from pathlib import Path

import pytest

from alita_sense.obac.yaml_loader import load_obac_yaml
from alita_sense.ontology.loader import load_tbox

TESTS_DIR = Path(__file__).resolve().parents[4] / "tests"
TBOX = TESTS_DIR / "蓝象工商数据0503.ttl"
OBAC = TESTS_DIR / "obac_predicate_functions_builtin_v3.yaml"


@pytest.mark.skipif(not TBOX.exists(), reason="TBox 用户输入文件未就位")
def test_tbox_parses() -> None:
    tbox = load_tbox(TBOX)
    stats = tbox.stats()
    # 蓝象工商数据 0503 的最小预期 (基于 M1.03 实测)
    assert stats.triples > 1000
    assert stats.classes >= 30
    assert stats.object_properties >= 40
    assert stats.data_properties >= 200


@pytest.mark.skipif(not OBAC.exists(), reason="OBAC YAML 用户输入文件未就位")
def test_obac_yaml_parses() -> None:
    data, stats = load_obac_yaml(OBAC)
    assert "predicate_functions" in data
    assert stats.predicate_count > 50  # M1.03 实测 62 条
