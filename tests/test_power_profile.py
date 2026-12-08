import importlib.util
import sys
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/isox-power-profile.py"


def load_module():
    spec = importlib.util.spec_from_file_location("isox_power_profile", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_profile_allowlist():
    module = load_module()
    assert module.ALLOWED == {"power-saver", "balanced", "performance"}


def test_profile_set_calls_powerprofilesctl(monkeypatch, capsys):
    module = load_module()
    monkeypatch.setattr(module.shutil, "which", lambda name: "/usr/bin/powerprofilesctl")
    completed = module.subprocess.CompletedProcess([], 0, "set", "")
    with patch.object(module, "run", return_value=completed) as run:
        monkeypatch.setattr(sys, "argv", ["isox-power-profile", "set", "performance"])
        assert module.main() == 0
    assert run.call_args.args[0] == ["/usr/bin/powerprofilesctl", "set", "performance"]
