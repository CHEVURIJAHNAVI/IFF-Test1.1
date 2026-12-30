"""Tests for data loading and validation including invalid fixture detection."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app.config import WORKSPACE_ROOT
from app.services.data_loader import DataLoader
from app.services.data_validator import DataValidator

FOUNDATION_DATA_ROOT = WORKSPACE_ROOT / "uc02-data-foundation" / "data"


@pytest.mark.parametrize("mode", ["demo", "extended"])
def test_processed_datasets_pass_zero_warnings_and_errors(mode: str):
    loader = DataLoader()
    validator = DataValidator()
    bundle = loader.load_mode(mode)
    report = validator.validate(bundle)
    assert report.passed is True
    assert report.critical_error_count == 0
    assert report.warning_count == 0
    assert report.total_datasets == 23


@pytest.mark.parametrize("mode", ["demo", "extended"])
def test_raw_foundation_datasets_surface_expected_warnings(mode: str):
    loader = DataLoader(data_root=FOUNDATION_DATA_ROOT)
    validator = DataValidator()
    bundle = loader.load_mode(mode)
    report = validator.validate(bundle)
    assert report.passed is True
    assert report.critical_error_count == 0
    assert report.warning_count == 4
    assert any("P07" in w for w in report.warnings)


def test_invalid_transfer_price_fixture_detected(tmp_path: Path):
    loader = DataLoader(data_root=FOUNDATION_DATA_ROOT)
    validator = DataValidator()
    demo_dir = loader.data_root / "demo"
    test_dir = tmp_path / "invalid_demo"
    shutil.copytree(demo_dir, test_dir)

    fixture = loader.data_root / "invalid_fixtures" / "incorrect_transfer_price.csv"
    shutil.copyfile(fixture, test_dir / "intercompany_transactions.csv")

    bundle = loader.load_directory(test_dir, mode="demo")
    report = validator.validate(bundle)
    assert report.passed is False
    assert report.critical_error_count >= 1
    tp_check = next(c for c in report.checks if c.check == "Historical transfer-price consistency")
    assert tp_check.passed is False
    assert len(report.excluded_records) == 1
    assert report.excluded_records[0]["record_id"] == "IC000001"
