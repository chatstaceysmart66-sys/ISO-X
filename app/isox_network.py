#!/usr/bin/env python3
"""NetworkManager-backed Wi-Fi actions for the ISO-X tray panel."""
from __future__ import annotations

import shutil
import subprocess
import uuid
from dataclasses import dataclass


class NetworkManagerError(RuntimeError):
    pass


@dataclass(frozen=True)
class AccessPoint:
    ssid: str
    security: str
    signal: int | None
    active: bool

    @property
    def secured(self) -> bool:
        return bool(self.security and self.security != "--")


@dataclass(frozen=True)
class SavedProfile:
    uuid: str
    name: str
    ssid: str
    autoconnect: bool
    permissions: str
    psk_flags: str
    security: str


def parse_nmcli_fields(line: str) -> list[str]:
    fields: list[str] = []
    field: list[str] = []
    escaped = False
    for character in line:
        if escaped:
            field.append(character)
            escaped = False
        elif character == "\\":
            escaped = True
        elif character == ":":
            fields.append("".join(field))
            field.clear()
        else:
            field.append(character)
    if escaped:
        field.append("\\")
    fields.append("".join(field))
    return fields


def _nmcli(args: list[str], *, password: str | None = None, ask: bool = False) -> str:
    executable = shutil.which("nmcli")
    if executable is None:
        raise NetworkManagerError("NetworkManager command nmcli is not installed")
    argv = [executable]
    if ask:
        argv.append("--ask")
    argv.extend(args)
    try:
        result = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            input=f"{password}\n" if password is not None else None,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise NetworkManagerError(str(error)) from error
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or "NetworkManager action failed"
        lowered = detail.lower()
        if any(term in lowered for term in (
            "wrong password", "incorrect password", "invalid password",
            "secrets were required", "4-way handshake", "authentication failed",
        )):
            detail = "Wi-Fi password was rejected or is missing"
        if password:
            detail = detail.replace(password, "[redacted]")
        raise NetworkManagerError(detail)
    return result.stdout


def _rows(output: str, expected_fields: int) -> list[list[str]]:
    rows = []
    for line in output.splitlines():
        fields = parse_nmcli_fields(line)
        if len(fields) == expected_fields:
            rows.append(fields)
    return rows


class NetworkManager:
    def status(self) -> dict:
        output = _nmcli(["-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"])
        devices = [
            {"device": device, "type": kind, "state": state, "connection": connection}
            for device, kind, state, connection in _rows(output, 4)
        ]
        radio = _nmcli(["-t", "radio", "wifi"]).strip().lower()
        return {
            "wifi_enabled": radio == "enabled",
            "devices": devices,
        }

    def scan(self) -> list[AccessPoint]:
        output = _nmcli([
            "-t", "-f", "IN-USE,SSID,SECURITY,SIGNAL",
            "device", "wifi", "list", "--rescan", "yes",
        ])
        strongest: dict[str, AccessPoint] = {}
        for in_use, ssid, security, raw_signal in _rows(output, 4):
            if not ssid:
                continue
            try:
                signal = max(0, min(100, int(raw_signal)))
            except ValueError:
                signal = 0
            access_point = AccessPoint(
                ssid=ssid,
                security=security,
                signal=signal,
                active=in_use in ("*", "yes"),
            )
            previous = strongest.get(ssid)
            if previous is None or access_point.signal > previous.signal:
                strongest[ssid] = access_point
            elif access_point.active and not previous.active:
                strongest[ssid] = access_point
        return sorted(strongest.values(), key=lambda item: (-item.signal, item.ssid.casefold()))

    def saved_profiles(self) -> list[SavedProfile]:
        output = _nmcli(["-t", "-f", "NAME,TYPE,UUID", "connection", "show"])
        profiles: list[SavedProfile] = []
        for name, kind, profile_uuid in _rows(output, 3):
            if kind not in ("802-11-wireless", "wifi"):
                continue
            details = _nmcli([
                "-t", "-f",
                "connection.id,connection.uuid,connection.autoconnect,"
                "connection.permissions,802-11-wireless.ssid,"
                "802-11-wireless-security.psk-flags,"
                "802-11-wireless-security.key-mgmt",
                "connection", "show", "uuid", profile_uuid,
            ])
            values = _rows(details, 7)
            if not values:
                continue
            (
                _profile_name, returned_uuid, autoconnect, permissions,
                ssid, psk_flags, security,
            ) = values[0]
            profiles.append(SavedProfile(
                uuid=returned_uuid,
                name=name,
                ssid=ssid,
                autoconnect=autoconnect.lower() in ("yes", "true", "1"),
                permissions=permissions,
                psk_flags=psk_flags,
                security=security,
            ))
        return profiles

    @staticmethod
    def _validate_ssid(ssid: str) -> None:
        if (
            not ssid
            or len(ssid.encode("utf-8")) > 32
            or any(ord(character) < 0x20 or ord(character) == 0x7F for character in ssid)
        ):
            raise NetworkManagerError("Wi-Fi network name must contain 1 to 32 UTF-8 bytes")

    def _secure_profile(self, profile_uuid: str, protected: bool) -> SavedProfile:
        modifications = [
            "connection.permissions", "",
            "connection.autoconnect", "yes",
        ]
        if protected:
            modifications.extend([
                "802-11-wireless-security.psk-flags", "0",
            ])
        _nmcli(["connection", "modify", "uuid", profile_uuid, *modifications])
        profiles = self.saved_profiles()
        profile = next((item for item in profiles if item.uuid == profile_uuid), None)
        if profile is None or profile.permissions or not profile.autoconnect:
            raise NetworkManagerError(
                "Could not verify a system-wide, automatic NetworkManager profile"
            )
        if protected and profile.psk_flags != "0":
            raise NetworkManagerError(
                "Wi-Fi secret is not configured for system-wide storage"
            )
        if protected:
            secret = _nmcli([
                "--show-secrets", "-g", "802-11-wireless-security.psk",
                "connection", "show", "uuid", profile_uuid,
            ]).strip()
            if not secret:
                raise NetworkManagerError(
                    "NetworkManager did not retain the Wi-Fi secret in the system profile"
                )
        return profile

    def connect(
        self,
        ssid: str,
        *,
        security: str = "auto",
        password: str | None = None,
        hidden: bool = False,
    ) -> str:
        self._validate_ssid(ssid)
        if password is not None and (
            len(password) > 1024
            or any(ord(character) < 0x20 or ord(character) == 0x7F for character in password)
        ):
            raise NetworkManagerError("Invalid Wi-Fi password")
        if security not in ("auto", "open", "wpa-psk", "sae"):
            raise NetworkManagerError("Unsupported Wi-Fi security type")

        profiles = self.saved_profiles()
        existing = next((item for item in profiles if item.ssid == ssid), None)
        if existing is not None:
            protected = bool(existing.security) or security in ("wpa-psk", "sae")
            profile = self._secure_profile(existing.uuid, protected)
            _nmcli(["connection", "up", "uuid", profile.uuid])
            return f"Connected to {ssid}"

        protected = security in ("wpa-psk", "sae") or (
            security == "auto" and password is not None
        )
        if protected and not password:
            raise NetworkManagerError("A Wi-Fi password is required")
        profile_name = f"ISO-X Wi-Fi {uuid.uuid4().hex[:8]}"
        add_args = [
            "connection", "add",
            "type", "wifi",
            "ifname", "*",
            "con-name", profile_name,
            "ssid", ssid,
            "connection.autoconnect", "yes",
            "connection.permissions", "",
        ]
        if hidden:
            add_args.extend(["802-11-wireless.hidden", "yes"])
        if protected:
            key_management = "sae" if security == "sae" else "wpa-psk"
            add_args.extend([
                "802-11-wireless-security.key-mgmt", key_management,
                "802-11-wireless-security.psk-flags", "0",
            ])
        _nmcli(add_args)
        created_profile = next(
            (profile for profile in self.saved_profiles() if profile.name == profile_name),
            None,
        )
        if created_profile is None:
            raise NetworkManagerError(
                "NetworkManager created the connection but did not expose its profile"
            )
        profile_uuid = created_profile.uuid
        try:
            _nmcli(
                ["connection", "up", "id", profile_name],
                password=password,
                ask=protected,
            )
            profile = self._secure_profile(profile_uuid, protected)
        except NetworkManagerError as error:
            try:
                _nmcli(["connection", "delete", "uuid", profile_uuid])
            except NetworkManagerError as cleanup_error:
                raise NetworkManagerError(
                    f"{error}; additionally failed to remove incomplete profile: {cleanup_error}"
                ) from error
            raise
        return f"Connected to {profile.ssid}"

    def forget(self, ssid: str) -> int:
        self._validate_ssid(ssid)
        profiles = [profile for profile in self.saved_profiles() if profile.ssid == ssid]
        for profile in profiles:
            _nmcli(["connection", "delete", "uuid", profile.uuid])
        return len(profiles)

    def disconnect_wifi(self) -> str:
        current = self.status()
        devices = [
            item for item in current["devices"]
            if item["type"] in ("wifi", "802-11-wireless")
            and item["state"].lower().startswith("connected")
        ]
        if not devices:
            return "Wi-Fi is already disconnected"
        _nmcli(["device", "disconnect", devices[0]["device"]])
        return f"Disconnected {devices[0]['device']}"

    def set_wifi_enabled(self, enabled: bool) -> str:
        _nmcli(["radio", "wifi", "on" if enabled else "off"])
        return "Wi-Fi enabled" if enabled else "Wi-Fi disabled"
