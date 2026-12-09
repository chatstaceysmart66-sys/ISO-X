import importlib.util
import sys
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/isox-system-control.py"


def load_module():
    spec = importlib.util.spec_from_file_location("isox_system_control", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_wifi_credential_validation_rejects_control_chars():
    module = load_module()
    assert not module.wifi_connect("bad\nssid").success
    assert not module.wifi_connect("ssid", "bad\npassword").success
    assert not module.wifi_connect("ssid", "x" * 1025).success


def test_wifi_status_preserves_escaped_delimiters_and_unicode_ssids():
    module = load_module()
    completed = module.subprocess.CompletedProcess(
        [],
        0,
        "yes:شبكة\\:العائلة:WPA2:81\nno:Lab\\\\Guest:WPA2:40\n",
        "",
    )
    with patch.object(module, "tool", return_value="/usr/bin/nmcli"), patch.object(
        module, "run", return_value=completed
    ):
        result = module.wifi_status()

    assert result.success
    assert result.data["networks"] == [
        {"active": True, "ssid": "شبكة:العائلة", "security": "WPA2", "signal": "81"},
        {"active": False, "ssid": "Lab\\Guest", "security": "WPA2", "signal": "40"},
    ]


def test_saved_wifi_unescapes_unicode_connection_names():
    module = load_module()
    completed = module.subprocess.CompletedProcess(
        [],
        0,
        "شبكة\\:البيت:802-11-wireless\nOffice:802-3-ethernet\n",
        "",
    )
    with patch.object(module, "tool", return_value="/usr/bin/nmcli"), patch.object(
        module, "run", return_value=completed
    ):
        result = module.saved_wifi()

    assert result.success
    assert result.data["networks"] == ["شبكة:البيت"]


def test_wifi_connect_sends_password_on_stdin_not_in_nmcli_arguments():
    module = load_module()
    completed = module.subprocess.CompletedProcess([], 0, "connected", "")
    with patch.object(module, "tool", return_value="/usr/bin/nmcli"), patch.object(module, "run", return_value=completed) as run:
        result = module.wifi_connect("Lab", "secret")
    assert result.success
    assert "secret" not in result.message
    argv = run.call_args.args[0]
    assert argv[:2] == ["/usr/bin/nmcli", "--ask"]
    assert "Lab" in argv
    assert "secret" not in argv
    assert run.call_args.kwargs["input_text"] == "secret\n"


def test_wifi_connect_redacts_password_from_nmcli_errors():
    module = load_module()
    completed = module.subprocess.CompletedProcess([], 1, "", "rejected secret")
    with patch.object(module, "tool", return_value="/usr/bin/nmcli"), patch.object(module, "run", return_value=completed):
        result = module.wifi_connect("Lab", "secret")
    assert not result.success
    assert "secret" not in result.message


def test_vpn_name_validation_rejects_control_chars():
    module = load_module()
    assert not module.vpn_connect("bad\nname").success
    assert not module.vpn_disconnect("bad\rname").success


def test_dns_status_uses_resolvectl_when_available(monkeypatch):
    module = load_module()
    completed = module.subprocess.CompletedProcess([], 0, "DNS Servers: 1.1.1.1 2606:4700:4700::1111\n", "")
    monkeypatch.setattr(module.shutil, "which", lambda name: "/usr/bin/resolvectl" if name == "resolvectl" else "/usr/bin/nmcli")
    with patch.object(module, "run", return_value=completed):
        result = module.dns_status()
    assert result.success
    assert "1.1.1.1" in result.data["servers"]


def test_lock_prefers_dm_tool(monkeypatch):
    module = load_module()
    monkeypatch.setattr(module.shutil, "which", lambda name: "/usr/bin/dm-tool" if name == "dm-tool" else None)
    completed = module.subprocess.CompletedProcess([], 0, "", "")
    with patch.object(module, "run", return_value=completed) as run:
        result = module.lock_session()
    assert result.success
    assert run.call_args.args[0] == ["/usr/bin/dm-tool", "lock"]


def test_audio_hotkey_actions_use_wireplumber_controls(monkeypatch):
    module = load_module()
    monkeypatch.setattr(
        module.shutil,
        "which",
        lambda name: "/usr/bin/wpctl" if name == "wpctl" else None,
    )
    completed = module.subprocess.CompletedProcess([], 0, "", "")
    with patch.object(module, "run", return_value=completed) as run:
        for action in ("up", "down", "mute"):
            result = module.audio_volume(action)
            assert result.success

    assert [call.args[0] for call in run.call_args_list] == [
        ["/usr/bin/wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "+5%"],
        ["/usr/bin/wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "-5%"],
        ["/usr/bin/wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"],
    ]
