"""Verificación estática local de contratos y fixtures; no arranca servicios."""

from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry
from referencing.jsonschema import DRAFT202012


HERE = Path(__file__).resolve().parent
API = HERE.parent
TOOLS = HERE / "tools.yaml"


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def main():
    paths = [TOOLS, *(API / f"{name}-openapi.yaml" for name in ("assistant", "sales", "events"))]
    registry = Registry().with_resources(
        (p.as_uri(), DRAFT202012.create_resource(load(p))) for p in paths
    )
    fixtures = load(HERE / "fixtures.yaml")
    tools = load(TOOLS)
    Draft202012Validator.check_schema(tools)
    names = [v["properties"]["name"]["const"] for v in tools["oneOf"]]

    def check(ref, value, valid=True):
        validator = Draft202012Validator(
            {"$ref": ref}, registry=registry, format_checker=FormatChecker()
        )
        if valid:
            validator.validate(value)
        elif validator.is_valid(value):
            raise ValueError(f"El contrato aceptó un ejemplo negativo de {ref}")

    calls = [example["call"]["name"] for example in fixtures["tools"]]
    if sorted(calls) != sorted(names) or len(set(names)) != 7:
        raise ValueError("Se requiere un intercambio por cada herramienta del registro")
    for example in fixtures["tools"]:
        call = example["call"]
        check(TOOLS.as_uri(), call)
        index = names.index(call["name"])
        check(f"{TOOLS.as_uri()}#/oneOf/{index}/x-result-schema", example["result"])
    for call in fixtures["invalidCalls"]:
        check(TOOLS.as_uri(), call, False)
    for group in ("bodies", "invalidBodies"):
        for example in fixtures[group]:
            path, fragment = example["schema"].split("#")
            check((API / path).as_uri() + "#" + fragment, example["value"], group == "bodies")
    print(f"OK: {len(calls)} intercambios, {len(fixtures['bodies'])} cuerpos y "
          f"{len(fixtures['invalidCalls']) + len(fixtures['invalidBodies'])} negativos.")


if __name__ == "__main__":
    main()
