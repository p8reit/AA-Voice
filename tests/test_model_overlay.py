"""Test the isolated overlay generator without torch, Docker or a GPU."""
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "prepare_model", Path(__file__).resolve().parents[1] / "tools/prepare_chatterbox_model.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

SOURCE = '''import os
GENERATION_MODE = os.getenv("CHATTERBOX_GENERATION_MODE", "baseline").casefold()
def get_model():
    global _model, _generation_contract
    with _model_lock:
        if _model is None:
            _model = ChatterboxTTS.from_pretrained(device=DEVICE)
            _generation_contract = _build_generation_contract(_model)
    return _model
def generate(request):
    return {
        "exaggeration": request.exaggeration,
        "cfg_weight": request.cfg_weight,
    }
def health():
    return {
        "provider": "chatterbox",
        "torch_version": "test",
    }
'''

class OverlayTests(unittest.TestCase):
    def test_selection_and_contract(self):
        result = module.build_server(SOURCE)
        self.assertIn('os.getenv("CHATTERBOX_MODEL", "standard")', result)
        self.assertIn("ChatterboxTurboTTS", result)
        self.assertIn('"model_variant": MODEL_VARIANT', result)
        self.assertIn('0.0 if MODEL_VARIANT == "turbo" else request.cfg_weight', result)
        self.assertIn('0.0 if MODEL_VARIANT == "turbo" else request.exaggeration', result)
        self.assertIn("candidate, contract", result)
        compile(result, "<overlay>", "exec")

    def test_unexpected_source_rejected(self):
        with self.assertRaises(ValueError):
            module.build_server(SOURCE.replace("ChatterboxTTS.from_pretrained", "other"))

    def test_already_patched_rejected(self):
        with self.assertRaises(ValueError):
            module.build_server(module.build_server(SOURCE))

if __name__ == "__main__":
    unittest.main()
