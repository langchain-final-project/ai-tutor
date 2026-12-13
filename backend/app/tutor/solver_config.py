"""Problem solving has independent settings; OCR and type review stay on Terra."""

import os
from pathlib import Path

from dotenv import dotenv_values

from app.ocr.terra import TerraVisionClient


SOL_MODEL = 'gpt-6.2-sol'
TERRA_MODEL = 'gpt-6.1-terra'
ROOT = Path(__file__).resolve().parents[3]


def solver_model():
    local = dotenv_values(ROOT / '.env')
    model = str(os.getenv('DIDGO_SOLVER_MODEL', local.get('DIDGO_SOLVER_MODEL') or SOL_MODEL)).strip()
    if model not in {SOL_MODEL, TERRA_MODEL}:
        raise ValueError('DIDGO_SOLVER_MODEL은 gpt-6.2-sol 또는 gpt-6.1-terra로 설정해 주세요.')
    return model


def solver_transport():
    return TerraVisionClient.from_env(prefix='DIDGO_SOLVER', model=solver_model())


def strict_output_schema(contract):
    """Require every property at the API boundary, including Pydantic default fields."""
    schema = contract.model_json_schema()

    def visit(node):
        if isinstance(node, dict):
            node.pop('default', None)
            if node.get('type') == 'object':
                node['additionalProperties'] = False
                node['required'] = list(node.get('properties', {}))
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    visit(schema)
    return schema
