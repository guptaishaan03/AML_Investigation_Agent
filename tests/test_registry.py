"""Chunk 6: the manifest must describe the pipeline exactly — drift is a failure."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.registry import dataset_fingerprint, load_manifest, pipeline_version, verify_drift  # noqa: E402


def test_no_drift():
    assert verify_drift() == []


def test_pipeline_string_composes_layer_versions():
    m = load_manifest()
    v = pipeline_version()
    for layer in ("policy", "calibration_floor", "explanation", "dataset"):
        assert m["layers"][layer]["version"] in v


def test_fingerprint_is_deterministic():
    assert dataset_fingerprint() == dataset_fingerprint()
    assert len(dataset_fingerprint()) == 64
