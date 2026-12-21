"""OPTIONAL TEMPLATE: runtime Agent authors output/runtime_adapter.py.

Read actual case/task/resources/output_contract FIRST. This template does not
contain or invent an official schema. Do not copy it unchanged and expect a run.
No code is ever imported from the input directory by the computation core.
"""
import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

# Replace with the actual input-root contract/schema/task path, never a fake file.
CONTRACT_SOURCE = None
# Replace with the actual object path, e.g. ['case_id'] or ['meta', 'case_id'].
CASE_ID_PATH = None


def normalize(input_dir):
    """Map actual figure.json/metadata only after reading their true schema.

    Optionally read Agent-authored normalized_input.json from this adapter's
    output directory. This is not an official input and is never bundled.
    Preserve every source and exact provenance anchor in the normalized plan.
    """
    input_dir = Path(input_dir)
    if not (input_dir / 'figure.json').is_file():
        raise ValueError('Actual figure.json is missing')
    raise ValueError('Read actual sources and implement a small source-grounded mapping')


def make_result(report):
    """Map actual keys/types/paths/status enum, no empty fillers.

    report['case_id'] is the true source id; do not generate or rename it.
    report['artifacts'] lists actual exports; figure_info.json already exists.
    report['case_status'] is LOCAL; translate to the real allowed status.
    Keep errors and missing_information on blocked/failed runs as schema allows.
    """
    raise ValueError('Implement actual output_contract mapping, not a guessed schema')


def validate_result(result):
    """Validate exact required keys, types, enums, case_id, version, and files.

    Prefer an already-installed schema validator only if the real contract gives
    JSON Schema. Never auto-install, download a schema or accept every result.
    Raise on each violation; return normally only when the real contract passes.
    """
    raise ValueError('No real output_contract validator has been authored yet')


# Optional: define BOTH make_figure_info(report) and validate_figure_info(info)
# if the actual contract specifies figure_info keys. Preserve hashes, mapping,
# ranges, calibration, scale geometry and verification through allowed fields or
# a contract-authorized supplementary runtime audit file.
