"""Ejecutar durante la preparación del entorno, nunca durante el arranque."""

import argparse

from huggingface_hub import snapshot_download

from app.adapters.embeddings import MODEL, REVISION

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache-dir")
    args = parser.parse_args()
    snapshot_download(
        MODEL,
        revision=REVISION,
        cache_dir=args.cache_dir,
        allow_patterns=["*.json", "*.model", "model.safetensors"],
        ignore_patterns=["onnx/*", "openvino/*"],
    )
