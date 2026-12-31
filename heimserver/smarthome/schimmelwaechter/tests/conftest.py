"""Tests für den Schimmelwächter. Ausführen (einmalig: pip install pytest-homeassistant-custom-component):
    cd heimserver/smarthome/schimmelwaechter && python -m pytest tests
"""
import pathlib
import sys

import pytest

ROOT = str(pathlib.Path(__file__).resolve().parents[1])
sys.path.insert(0, ROOT)
import custom_components  # noqa: E402

if ROOT + "/custom_components" not in custom_components.__path__:
    custom_components.__path__.append(ROOT + "/custom_components")


@pytest.fixture(autouse=True)
def auto_enable(recorder_mock, enable_custom_integrations):
    yield
