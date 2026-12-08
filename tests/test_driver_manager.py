import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/isox-driver-manager.py"


def load_module():
    spec = importlib.util.spec_from_file_location("isox_driver_manager", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_refuses_packages_outside_allowlist():
    module = load_module()
    success, message = module.install_packages(["nvidia-unknown"])
    assert not success
    assert "Refused unapproved package" in message


def test_recommendations_are_debian_allowlist_only(monkeypatch):
    module = load_module()
    monkeypatch.setattr(module, "pci_text", lambda: "00:02 VGA compatible controller: Intel Corporation")
    monkeypatch.setattr(module, "cpu_vendor", lambda: "intel")
    packages = module.recommendations()
    assert "intel-microcode" in packages
    assert set(packages) <= module.ALLOWED_PACKAGES
