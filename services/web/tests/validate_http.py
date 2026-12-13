"""Validate DOM test exchanges against the unchanged API contracts."""

import json
import runpy
import sys
from pathlib import Path

import yaml
from referencing.jsonschema import DRAFT202012

ROOT = Path(__file__).resolve().parents[3]
API = ROOT / "docs/api"


def main():
    if "--fixtures" in sys.argv:
        print(
            json.dumps(
                yaml.safe_load((API / "assistant-tools/fixtures.yaml").read_text())
            )
        )
        return
    contracts_class = runpy.run_path(
        str(ROOT / "services/assistant-service/app/tools/contracts.py")
    )["Contracts"]
    contracts = contracts_class(API)
    identity = API / "identity-openapi.yaml"
    contracts.registry = contracts.registry.with_resource(
        identity.as_uri(),
        DRAFT202012.create_resource(yaml.safe_load(identity.read_text())),
    )
    for example in json.load(sys.stdin):
        contracts.validate(
            example["document"],
            "/components/schemas/" + example["schema"],
            example["value"],
        )


if __name__ == "__main__":
    main()
