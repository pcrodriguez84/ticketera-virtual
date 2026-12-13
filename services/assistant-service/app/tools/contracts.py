"""Load local, packaged contract documents without remote schema retrieval."""

from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry
from referencing.jsonschema import DRAFT202012


class Contracts:
    def __init__(self, directory: Path):
        self.directory = directory.resolve()
        paths = [self.directory / "assistant-tools/tools.yaml"]
        paths += [
            self.directory / f"{name}-openapi.yaml"
            for name in ("assistant", "sales", "events")
        ]
        documents = {path: yaml.safe_load(path.read_text()) for path in paths}
        self.registry = Registry().with_resources(
            (path.as_uri(), DRAFT202012.create_resource(value))
            for path, value in documents.items()
        )
        self.tools = documents[paths[0]]
        self.names = [v["properties"]["name"]["const"] for v in self.tools["oneOf"]]

    def validate(self, document, fragment, value):
        reference = (self.directory / document).as_uri() + "#" + fragment
        Draft202012Validator(
            {"$ref": reference}, registry=self.registry, format_checker=FormatChecker()
        ).validate(value)

    def call(self, value):
        self.validate("assistant-tools/tools.yaml", "", value)

    def result(self, name, value):
        index = self.names.index(name)
        self.validate(
            "assistant-tools/tools.yaml", f"/oneOf/{index}/x-result-schema", value
        )
