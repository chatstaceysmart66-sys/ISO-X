#!/usr/bin/env python3
"""Read-only hardware inventory for ISO-X. It never installs or loads drivers."""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import asdict, dataclass
from typing import Iterable


@dataclass(frozen=True)
class DeviceRecord:
    category: str
    identity: str
    kernel_name: str
    details: str


def _run(command: list[str]) -> str:
    executable = shutil.which(command[0])
    if not executable:
        return ""
    try:
        result = subprocess.run(
            [executable, *command[1:]],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout if result.returncode == 0 else ""


def pci_records() -> list[DeviceRecord]:
    output = _run(["lspci", "-mm", "-k"])
    records: list[DeviceRecord] = []
    current: list[str] = []
    for line in output.splitlines():
        if line and not line.startswith("\t") and current:
            records.extend(_parse_pci_block(current))
            current = []
        current.append(line)
    if current:
        records.extend(_parse_pci_block(current))
    return records


def _parse_pci_block(lines: Iterable[str]) -> list[DeviceRecord]:
    rows = list(lines)
    if not rows:
        return []
    identity = rows[0].strip()
    lowered = identity.lower()
    if any(token in lowered for token in ("vga", "3d controller", "display")):
        category = "graphics"
    elif "network controller" in lowered or "ethernet controller" in lowered or "wireless" in lowered:
        category = "network"
    elif "audio" in lowered or "signal processing" in lowered:
        category = "audio"
    elif "sata" in lowered or "non-volatile memory" in lowered or "raid" in lowered:
        category = "storage"
    elif "usb controller" in lowered:
        category = "usb"
    else:
        category = "pci"
    kernel_name = ""
    for line in rows:
        if "Kernel driver in use:" in line:
            kernel_name = line.split(":", 1)[1].strip()
            break
    return [DeviceRecord(category, identity, kernel_name, " | ".join(rows))]


def usb_records() -> list[DeviceRecord]:
    output = _run(["lsusb"])
    return [
        DeviceRecord("usb", line.strip(), "", "USB device")
        for line in output.splitlines()
        if line.strip()
    ]


def block_records() -> list[DeviceRecord]:
    output = _run(["lsblk", "-ndo", "NAME,TYPE,MODEL,SERIAL"])
    records: list[DeviceRecord] = []
    for line in output.splitlines():
        fields = line.split()
        if fields:
            records.append(
                DeviceRecord(
                    "storage",
                    " ".join(fields),
                    fields[0],
                    "Block device",
                )
            )
    return records


def main() -> int:
    records = pci_records() + usb_records() + block_records()
    print(json.dumps([asdict(record) for record in records], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
