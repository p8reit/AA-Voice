"""Prepare an isolated Patrick Chatterbox server override; never edit upstream."""
import argparse
import ast
import json
from pathlib import Path


def build_server(source):
    replacements = [
        ('GENERATION_MODE = os.getenv("CHATTERBOX_GENERATION_MODE", "baseline").casefold()',
         '''GENERATION_MODE = os.getenv("CHATTERBOX_GENERATION_MODE", "baseline").casefold()
MODEL_VARIANT = os.getenv("CHATTERBOX_MODEL", "standard").casefold()'''),
        ('_model = ChatterboxTTS.from_pretrained(device=DEVICE)\n            _generation_contract = _build_generation_contract(_model)',
         '''if MODEL_VARIANT == "standard":
                model_class = ChatterboxTTS
            elif MODEL_VARIANT == "turbo":
                if GENERATION_MODE != "baseline":
                    raise RuntimeError("Turbo requires baseline generation mode")
                from chatterbox.tts_turbo import ChatterboxTurboTTS
                model_class = ChatterboxTurboTTS
            else:
                raise RuntimeError("CHATTERBOX_MODEL must be standard or turbo")
            candidate = model_class.from_pretrained(device=DEVICE)
            contract = _build_generation_contract(candidate)
            if "audio_prompt_path" not in contract.public_parameters:
                raise RuntimeError("Model does not support reference audio")
            _model, _generation_contract = candidate, contract'''),
        ('"exaggeration": request.exaggeration,\n        "cfg_weight": request.cfg_weight,',
         '''"exaggeration": 0.0 if MODEL_VARIANT == "turbo" else request.exaggeration,
        "cfg_weight": 0.0 if MODEL_VARIANT == "turbo" else request.cfg_weight,'''),
        ('"provider": "chatterbox",\n        "torch_version":',
         '''"provider": "chatterbox",
        "model_variant": MODEL_VARIANT,
        "torch_version":'''),
    ]
    for old, new in replacements:
        if source.count(old) != 1:
            raise ValueError("Unexpected upstream server layout: " + old.splitlines()[0])
        source = source.replace(old, new, 1)
    ast.parse(source)
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    source = args.source.resolve()
    output = args.output.resolve()
    if source == output or output.exists():
        parser.error("Output must be a new directory, separate from upstream")
    patched = build_server(source.read_text())
    output.mkdir(parents=True, mode=0o700)
    (output / "server.py").write_text(patched)
    # JSON is valid Compose YAML. A literal absolute host path avoids merge ambiguity.
    override = {"services": {"chatterbox": {
        "environment": {"CHATTERBOX_MODEL": "${CHATTERBOX_MODEL:-standard}"},
        "volumes": [str(output / "server.py") + ":/service/server.py:ro"],
    }}}
    (output / "compose.model.json").write_text(json.dumps(override, indent=2) + "\n")
    print(output / "compose.model.json")


if __name__ == "__main__":
    main()
