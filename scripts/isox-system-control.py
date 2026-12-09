#!/usr/bin/env python3
"""Real Debian system controls for ISO-X network, audio, power, and session actions."""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Result:
    success: bool
    message: str
    data: dict | None = None


def run(
    argv: list[str],
    timeout: int = 20,
    *,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        input=input_text,
        timeout=timeout,
        check=False,
    )


def tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"{name} is not installed")
    return path


def parse_nmcli_terse_fields(line: str) -> list[str]:
    fields = []
    field = []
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


def network_status() -> Result:
    nmcli = tool("nmcli")
    result = run([nmcli, "-t", "-f", "TYPE,STATE,CONNECTION", "device", "status"])
    if result.returncode:
        return Result(False, result.stderr.strip() or "NetworkManager status failed")
    devices = []
    for line in result.stdout.splitlines():
        fields = parse_nmcli_terse_fields(line)
        if len(fields) >= 3:
            devices.append({"type": fields[0], "state": fields[1], "connection": fields[2]})
    return Result(True, "Network status read", {"devices": devices})


def wifi_status() -> Result:
    nmcli = tool("nmcli")
    result = run([nmcli, "-t", "-f", "ACTIVE,SSID,SECURITY,SIGNAL", "device", "wifi", "list"])
    if result.returncode:
        return Result(False, result.stderr.strip() or "Wi-Fi scan failed")
    networks = []
    for line in result.stdout.splitlines():
        fields = parse_nmcli_terse_fields(line)
        if len(fields) >= 4:
            networks.append({
                "active": fields[0] == "yes",
                "ssid": fields[1],
                "security": fields[2],
                "signal": fields[3],
            })
    return Result(True, "Wi-Fi networks read", {"networks": networks})


def wifi_connect(ssid: str, password: str = "") -> Result:
    if not ssid or len(ssid) > 256:
        return Result(False, "Invalid Wi-Fi network name")
    if "\n" in ssid or "\r" in ssid or "\n" in password or "\r" in password or len(password) > 1024:
        return Result(False, "Invalid Wi-Fi credential")
    nmcli = tool("nmcli")
    argv = [nmcli, "--ask", "device", "wifi", "connect", ssid]
    result = run(argv, timeout=45, input_text=f"{password}\n" if password else None)
    if result.returncode:
        message = result.stderr.strip() or "Wi-Fi connection failed"
        if password:
            message = message.replace(password, "[redacted]")
        return Result(False, message)
    return Result(True, f"Connected or connecting to {ssid}")


def saved_wifi() -> Result:
    nmcli = tool("nmcli")
    result = run([nmcli, "-t", "-f", "NAME,TYPE", "connection", "show"])
    if result.returncode:
        return Result(False, result.stderr.strip() or "Saved connections could not be read")
    networks = []
    for line in result.stdout.splitlines():
        fields = parse_nmcli_terse_fields(line)
        if len(fields) == 2 and fields[1] == "802-11-wireless":
            networks.append(fields[0])
    return Result(True, "Saved Wi-Fi connections read", {"networks": networks})


def vpn_status() -> Result:
    nmcli = tool("nmcli")
    result = run([nmcli, "-t", "-f", "NAME,TYPE,STATE", "connection", "show"])
    if result.returncode:
        return Result(False, result.stderr.strip() or "VPN status failed")
    connections = []
    active = []
    for line in result.stdout.splitlines():
        fields = parse_nmcli_terse_fields(line)
        if len(fields) == 3 and "vpn" in fields[1].lower():
            record = {"name": fields[0], "active": fields[2].lower() == "activated"}
            connections.append(record)
            if record["active"]:
                active.append(record["name"])
    return Result(True, "VPN status read", {"connections": connections, "active": active})


def vpn_connect(name: str) -> Result:
    if not name or len(name) > 256 or "\n" in name or "\r" in name:
        return Result(False, "Invalid VPN connection name")
    nmcli = tool("nmcli")
    result = run([nmcli, "connection", "up", "id", name], timeout=60)
    if result.returncode:
        return Result(False, result.stderr.strip() or "VPN connection failed")
    return Result(True, f"VPN connection {name} activated")


def vpn_disconnect(name: str) -> Result:
    if not name or len(name) > 256 or "\n" in name or "\r" in name:
        return Result(False, "Invalid VPN connection name")
    nmcli = tool("nmcli")
    result = run([nmcli, "connection", "down", "id", name], timeout=60)
    if result.returncode:
        return Result(False, result.stderr.strip() or "VPN disconnection failed")
    return Result(True, f"VPN connection {name} disconnected")


def dns_status() -> Result:
    resolvectl = shutil.which("resolvectl")
    if resolvectl:
        result = run([resolvectl, "status"])
        if result.returncode == 0:
            dns_servers = []
            for line in result.stdout.splitlines():
                stripped = line.strip()
                if stripped.startswith("DNS Servers:"):
                    dns_servers.extend(stripped.split(":", 1)[1].split())
            return Result(True, "DNS status read", {"servers": dns_servers})
    nmcli = tool("nmcli")
    result = run([nmcli, "-t", "-f", "IP4.DNS,IP6.DNS", "device", "show"])
    if result.returncode:
        return Result(False, result.stderr.strip() or "DNS status failed")
    servers = sorted({part for line in result.stdout.splitlines() for part in line.split(":")[1:] if part})
    return Result(True, "DNS status read", {"servers": servers})


def audio_volume(action: str, value: str = "") -> Result:
    wpctl = shutil.which("wpctl")
    pactl = shutil.which("pactl")
    if wpctl:
        argv = [wpctl, "set-volume", "@DEFAULT_AUDIO_SINK@"]
        if action == "mute":
            argv[-1:] = ["@DEFAULT_AUDIO_SINK@", "toggle"]
            argv = [wpctl, "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]
        elif action == "set" and value:
            argv.append(value)
        else:
            argv[-1:] = ["@DEFAULT_AUDIO_SINK@", "+5%" if action == "up" else "-5%"]
    elif pactl:
        if action == "mute":
            argv = [pactl, "set-sink-mute", "@DEFAULT_SINK@", "toggle"]
        elif action == "set" and value:
            argv = [pactl, "set-sink-volume", "@DEFAULT_SINK@", value]
        else:
            argv = [pactl, "set-sink-volume", "@DEFAULT_SINK@", "+5%" if action == "up" else "-5%"]
    else:
        raise RuntimeError("PipeWire/WirePlumber or PulseAudio control is not installed")
    result = run(argv)
    if result.returncode:
        return Result(False, result.stderr.strip() or "Audio control failed")
    return Result(True, f"Audio {action} applied")


def power_action(action: str) -> Result:
    allowed = {"suspend": "suspend", "hibernate": "hibernate", "reboot": "reboot", "poweroff": "poweroff"}
    if action not in allowed:
        return Result(False, "Unsupported power action")
    systemctl = tool("systemctl")
    result = run([systemctl, allowed[action]], timeout=30)
    if result.returncode:
        return Result(False, result.stderr.strip() or f"{action} failed")
    return Result(True, f"{action} requested")


def lock_session() -> Result:
    dm_tool = shutil.which("dm-tool")
    if dm_tool:
        result = run([dm_tool, "lock"])
        if result.returncode == 0:
            return Result(True, "Screen locked")
    loginctl = shutil.which("loginctl")
    if loginctl:
        result = run([loginctl, "lock-session"])
        if result.returncode == 0:
            return Result(True, "Screen lock requested")
    return Result(False, "No usable screen-lock interface was found")


def battery_status() -> Result:
    upower = shutil.which("upower")
    if not upower:
        return Result(False, "UPower is not installed")
    result = run([upower, "-i", "/org/freedesktop/UPower/devices/DisplayDevice"])
    if result.returncode:
        return Result(False, result.stderr.strip() or "Battery status failed")
    fields = {}
    for line in result.stdout.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return Result(True, "Power status read", {"power": fields})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ISO-X system controls")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("network-status")
    sub.add_parser("wifi-status")
    wifi = sub.add_parser("wifi-connect")
    wifi.add_argument("ssid")
    wifi.add_argument(
        "--password-stdin",
        action="store_true",
        help="read the Wi-Fi password from stdin instead of exposing it in process arguments",
    )
    sub.add_parser("saved-wifi")
    sub.add_parser("vpn-status")
    vpn = sub.add_parser("vpn-connect")
    vpn.add_argument("name")
    vpn_down = sub.add_parser("vpn-disconnect")
    vpn_down.add_argument("name")
    sub.add_parser("dns-status")
    audio = sub.add_parser("audio")
    audio.add_argument("action", choices=("up", "down", "mute", "set"))
    audio.add_argument("--value", default="")
    power = sub.add_parser("power")
    power.add_argument("action", choices=("suspend", "hibernate", "reboot", "poweroff"))
    sub.add_parser("lock")
    sub.add_parser("battery")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "network-status":
            result = network_status()
        elif args.command == "wifi-status":
            result = wifi_status()
        elif args.command == "wifi-connect":
            password = sys.stdin.readline().rstrip("\r\n") if args.password_stdin else ""
            result = wifi_connect(args.ssid, password)
        elif args.command == "saved-wifi":
            result = saved_wifi()
        elif args.command == "vpn-status":
            result = vpn_status()
        elif args.command == "vpn-connect":
            result = vpn_connect(args.name)
        elif args.command == "vpn-disconnect":
            result = vpn_disconnect(args.name)
        elif args.command == "dns-status":
            result = dns_status()
        elif args.command == "audio":
            result = audio_volume(args.action, args.value)
        elif args.command == "power":
            result = power_action(args.action)
        elif args.command == "lock":
            result = lock_session()
        else:
            result = battery_status()
    except (RuntimeError, subprocess.TimeoutExpired, OSError) as error:
        result = Result(False, str(error))
    print(result.message)
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
