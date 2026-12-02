"""The PDF copy's LibreOffice command is the one the cloud computer's conformance runs."""

import importlib.util
from pathlib import Path

from atlas.published_results import pdf_copy_command

CONFORMANCE = Path(__file__).parents[1] / "infra/cloud-computer/conformance/office_copy.py"


def test_the_cloud_computer_checks_the_command_the_engine_sends() -> None:
    specification = importlib.util.spec_from_file_location("office_copy", CONFORMANCE)
    assert specification and specification.loader
    office_copy = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(office_copy)

    assert pdf_copy_command("-Acme deck.pptx") == office_copy.COPY
