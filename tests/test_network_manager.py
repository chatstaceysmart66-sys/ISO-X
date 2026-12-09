from __future__ import annotations

import subprocess

import pytest

from app import isox_network


class MockNetworkManager:
    def __init__(self):
        self.profiles = {}
        self.calls = []
        self.next_uuid = 1
        self.access_points = (
            "*:Cafe\\:West:WPA2:78\n"
            ":Open Guest:--:62\n"
            ":Cafe\\:West:WPA2:42\n"
            ":شبكة\\:البيت:WPA2:91\n"
        )

    @staticmethod
    def _result(argv, code=0, stdout="", stderr=""):
        return subprocess.CompletedProcess(argv, code, stdout, stderr)

    def run(self, argv, *, capture_output, text, input, timeout, check):
        self.calls.append((argv, input))
        args = list(argv[1:])
        if args and args[0] == "--ask":
            args.pop(0)
        if args and args[0] == "--show-secrets":
            uuid_value = args[-1]
            secret = self.profiles[uuid_value].get("password", "")
            return self._result(argv, stdout=f"{secret}\n" if secret else "\n")
        if args[:2] == ["-t", "radio"]:
            return self._result(argv, stdout="enabled\n")
        if args[:2] == ["-t", "-f"] and args[-5:] == [
            "device", "wifi", "list", "--rescan", "yes",
        ]:
            return self._result(argv, stdout=self.access_points)
        if args[:2] == ["-t", "-f"] and args[-2:] == ["device", "status"]:
            return self._result(
                argv,
                stdout="wlan0:wifi:connected:Cafe\\:West\neth0:ethernet:disconnected:\n",
            )
        if args[:2] == ["-t", "-f"] and args[-2:] == ["connection", "show"]:
            rows = [
                f"{item['name']}:{'802-11-wireless'}:{profile_uuid}"
                for profile_uuid, item in self.profiles.items()
            ]
            return self._result(argv, stdout="\n".join(rows) + ("\n" if rows else ""))
        if args[:2] == ["-t", "-f"] and args[-4:-1] == [
            "connection", "show", "uuid",
        ]:
            profile_uuid = args[-1]
            item = self.profiles[profile_uuid]
            fields = (
                item["name"], profile_uuid, item["autoconnect"],
                item["permissions"].replace("\\", "\\\\").replace(":", "\\:"),
                item["ssid"].replace("\\", "\\\\").replace(":", "\\:"),
                item["psk_flags"], item["security"],
            )
            return self._result(argv, stdout=":".join(fields) + "\n")
        if args[:2] == ["-g", "802-11-wireless-security.psk"]:
            profile_uuid = args[-1]
            secret = self.profiles[profile_uuid].get("password", "")
            return self._result(argv, stdout=f"{secret}\n" if secret else "\n")
        if args[:2] == ["connection", "add"]:
            profile_uuid = f"mock-uuid-{self.next_uuid}"
            self.next_uuid += 1
            settings = {}
            for index in range(2, len(args) - 1, 2):
                settings[args[index]] = args[index + 1]
            self.profiles[profile_uuid] = {
                "name": settings["con-name"],
                "ssid": settings["ssid"],
                "autoconnect": settings.get("connection.autoconnect", "no"),
                "permissions": settings.get("connection.permissions", ""),
                "psk_flags": settings.get("802-11-wireless-security.psk-flags", ""),
                "security": settings.get("802-11-wireless-security.key-mgmt", ""),
                "hidden": settings.get("802-11-wireless.hidden") == "yes",
                "password": "",
            }
            return self._result(argv, stdout="Connection successfully added\n")
        if args[:2] == ["connection", "modify"]:
            item = self.profiles[args[3]]
            settings = args[4:]
            for index in range(0, len(settings), 2):
                key, value = settings[index:index + 2]
                if key == "connection.autoconnect":
                    item["autoconnect"] = value
                elif key == "connection.permissions":
                    item["permissions"] = value
                elif key == "802-11-wireless-security.psk-flags":
                    item["psk_flags"] = value
            return self._result(argv)
        if args[:2] == ["connection", "up"]:
            if args[2] == "id":
                item = next(item for item in self.profiles.values() if item["name"] == args[3])
                profile_uuid = next(key for key, value in self.profiles.items() if value is item)
            else:
                profile_uuid = args[3]
                item = self.profiles[profile_uuid]
            provided_password = input.rstrip("\n") if input is not None else ""
            if item["security"] and not (provided_password or item.get("password")):
                return self._result(
                    argv, code=4, stderr="Error: Secrets were required, but not provided.\n",
                )
            if item["security"] and provided_password == "wrong":
                return self._result(
                    argv, code=4, stderr="Error: Secrets were required, but not provided.\n",
                )
            if item["security"]:
                if provided_password:
                    item["password"] = provided_password
            return self._result(argv, stdout=f"Device '{item['ssid']}' activated\n")
        if args[:2] == ["connection", "delete"]:
            self.profiles.pop(args[3], None)
            return self._result(argv)
        if args[:2] == ["device", "disconnect"]:
            return self._result(argv)
        if args[:2] == ["radio", "wifi"]:
            return self._result(argv)
        return self._result(argv, code=2, stderr=f"Unexpected nmcli call: {args!r}")


@pytest.fixture
def mock_network_manager(monkeypatch):
    fake = MockNetworkManager()
    monkeypatch.setattr(isox_network.shutil, "which", lambda name: "/usr/bin/nmcli")
    monkeypatch.setattr(isox_network.subprocess, "run", fake.run)
    return fake


def test_scan_sorts_by_signal_deduplicates_bssid_and_keeps_unicode(mock_network_manager):
    networks = isox_network.NetworkManager().scan()
    assert [(item.ssid, item.signal) for item in networks] == [
        ("شبكة:البيت", 91), ("Cafe:West", 78), ("Open Guest", 62),
    ]
    assert networks[1].active
    assert networks[1].secured and networks[2].secured is False


def test_open_network_creates_autoconnect_system_profile_without_password(mock_network_manager):
    manager = isox_network.NetworkManager()
    result = manager.connect("Open Guest", security="open")
    profile = next(iter(mock_network_manager.profiles.values()))
    assert result == "Connected to Open Guest"
    assert profile["autoconnect"] == "yes"
    assert profile["permissions"] == ""
    assert profile["password"] == ""
    assert not profile["security"]
    assert all("password" not in argv for argv, _ in mock_network_manager.calls)


def test_protected_network_secret_is_stdin_only_and_system_owned(mock_network_manager):
    manager = isox_network.NetworkManager()
    result = manager.connect("Cafe:West", security="wpa-psk", password="test secret")
    profile = next(iter(mock_network_manager.profiles.values()))
    assert result == "Connected to Cafe:West"
    assert profile["autoconnect"] == "yes"
    assert profile["permissions"] == ""
    assert profile["psk_flags"] == "0"
    assert profile["password"] == "test secret"
    activation = next(
        (argv, data) for argv, data in mock_network_manager.calls
        if "connection" in argv and "up" in argv
    )
    assert "--ask" in activation[0]
    assert activation[1] == "test secret\n"
    assert all("test secret" not in argv for argv, _ in mock_network_manager.calls)


def test_wrong_password_reports_auth_failure_and_removes_incomplete_profile(mock_network_manager):
    with pytest.raises(isox_network.NetworkManagerError, match="password was rejected"):
        isox_network.NetworkManager().connect(
            "Cafe:West", security="wpa-psk", password="wrong",
        )
    assert not mock_network_manager.profiles
    assert any("connection" in argv and "delete" in argv for argv, _ in mock_network_manager.calls)


def test_hidden_wpa3_network_sets_hidden_and_sae_profile(mock_network_manager):
    isox_network.NetworkManager().connect(
        "Private Lab", security="sae", password="test secret", hidden=True,
    )
    profile = next(iter(mock_network_manager.profiles.values()))
    assert profile["hidden"]
    assert profile["security"] == "sae"
    assert profile["psk_flags"] == "0"


def test_saved_profile_connects_without_prompt(mock_network_manager):
    mock_network_manager.profiles["saved-uuid"] = {
        "name": "Home", "ssid": "Home", "autoconnect": "yes",
        "permissions": "", "psk_flags": "0", "security": "wpa-psk",
        "hidden": False, "password": "stored secret",
    }
    assert isox_network.NetworkManager().connect("Home") == "Connected to Home"
    activation = next(
        (argv, data) for argv, data in mock_network_manager.calls
        if "connection" in argv and "up" in argv
    )
    assert "--ask" not in activation[0]
    assert activation[1] is None


def test_saved_agent_secret_is_converted_to_system_owned_profile(mock_network_manager):
    mock_network_manager.profiles["saved-uuid"] = {
        "name": "Home", "ssid": "Home", "autoconnect": "no",
        "permissions": "user:user", "psk_flags": "1", "security": "wpa-psk",
        "hidden": False, "password": "stored secret",
    }
    isox_network.NetworkManager().connect("Home")
    profile = mock_network_manager.profiles["saved-uuid"]
    assert profile["autoconnect"] == "yes"
    assert profile["permissions"] == ""
    assert profile["psk_flags"] == "0"


def test_forget_deletes_matching_saved_profile(mock_network_manager):
    mock_network_manager.profiles["saved-uuid"] = {
        "name": "Home", "ssid": "Home", "autoconnect": "yes",
        "permissions": "", "psk_flags": "0", "security": "wpa-psk",
        "hidden": False, "password": "stored secret",
    }
    assert isox_network.NetworkManager().forget("Home") == 1
    assert not mock_network_manager.profiles


def test_radio_can_be_disabled_and_connected_wifi_disconnected(mock_network_manager):
    manager = isox_network.NetworkManager()
    assert manager.set_wifi_enabled(False) == "Wi-Fi disabled"
    assert manager.disconnect_wifi() == "Disconnected wlan0"


def test_ssid_and_password_reject_control_characters(mock_network_manager):
    manager = isox_network.NetworkManager()
    with pytest.raises(isox_network.NetworkManagerError):
        manager.connect("Invalid\x00SSID", security="open")
    with pytest.raises(isox_network.NetworkManagerError):
        manager.connect("Protected", security="wpa-psk", password="bad\tpassword")
