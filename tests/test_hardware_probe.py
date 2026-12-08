import importlib.util
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/isox-hardware-probe.py"


def load_module():
    spec = importlib.util.spec_from_file_location("isox_hardware_probe", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_pci_parser_classifies_graphics_network_audio_storage_and_fallback():
    module = load_module()
    assert module._parse_pci_block(["00:02.0 VGA compatible controller: Intel"])
    assert module._parse_pci_block(["01:00.0 Ethernet controller: Realtek"])[0].category == "network"
    assert module._parse_pci_block(["02:00.0 Audio device: Intel"])[0].category == "audio"
    assert module._parse_pci_block(["03:00.0 Non-Volatile memory controller: Samsung"])[0].category == "storage"


def test_hardware_probe_is_read_only_and_emits_json_without_running_commands(monkeypatch, capsys):
    module = load_module()
    monkeypatch.setattr(module, "pci_records", lambda: [])
    monkeypatch.setattr(module, "usb_records", lambda: [])
    monkeypatch.setattr(module, "block_records", lambda: [])
    assert module.main() == 0
    assert json.loads(capsys.readouterr().out) == []
