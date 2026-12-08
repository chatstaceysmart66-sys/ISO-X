#!/usr/bin/env python3
"""Debian-Trixie hardware package recommendations and controlled installation."""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path


ALLOWED_PACKAGES = {
    "intel-microcode",
    "amd64-microcode",
    "firmware-linux",
    "firmware-linux-nonfree",
    "firmware-misc-nonfree",
    "firmware-amd-graphics",
    "firmware-iwlwifi",
    "firmware-realtek",
    "firmware-atheros",
    "firmware-brcm80211",
    "firmware-mediatek",
    "firmware-intel-sound",
    "firmware-sof-signed",
    "intel-media-va-driver",
    "intel-media-va-driver-non-free",
    "mesa-vulkan-drivers",
    "nvidia-driver",
}


def run(argv: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)


def pci_text() -> str:
    lspci = shutil.which("lspci")
    if not lspci:
        raise RuntimeError("PCI hardware detection requires pciutils (lspci).")
    result = run([lspci, "-mm", "-k"])
    if result.returncode != 0:
        details = (result.stderr or result.stdout or "no diagnostic output").strip()
        raise RuntimeError(f"PCI hardware detection failed: {details}")
    return result.stdout


def cpu_vendor() -> str:
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="utf-8")
    except OSError:
        return ""
    if "vendor_id" not in text:
        return ""
    lowered = text.lower()
    if "genuineintel" in lowered:
        return "intel"
    if "authenticamd" in lowered:
        return "amd"
    return ""


def recommendations() -> list[str]:
    pci = pci_text().lower()
    found: set[str] = set()
    vendor = cpu_vendor()
    if vendor == "intel":
        found.add("intel-microcode")
    elif vendor == "amd":
        found.add("amd64-microcode")

    if "intel" in pci and any(token in pci for token in ("vga", "3d controller", "display")):
        found.update({"firmware-linux", "firmware-misc-nonfree", "intel-media-va-driver", "mesa-vulkan-drivers"})
    if "amd" in pci or "ati technologies" in pci:
        found.update({"firmware-linux", "firmware-amd-graphics", "mesa-vulkan-drivers"})
    if "nvidia" in pci:
        found.update({"firmware-linux", "firmware-misc-nonfree", "nvidia-driver"})
    if "network controller" in pci:
        if "intel" in pci:
            found.add("firmware-iwlwifi")
        if "realtek" in pci:
            found.add("firmware-realtek")
        if "mediatek" in pci:
            found.add("firmware-mediatek")
        if "atheros" in pci or "qualcomm" in pci:
            found.update({"firmware-atheros", "firmware-linux"})
        if "broadcom" in pci:
            found.add("firmware-brcm80211")
    if "audio" in pci:
        found.update({"firmware-intel-sound", "firmware-sof-signed"})
    return sorted(found & ALLOWED_PACKAGES)


def package_status(packages: list[str]) -> list[dict[str, str]]:
    dpkg_query = shutil.which("dpkg-query")
    if not dpkg_query:
        return [{"package": package, "status": "unknown"} for package in packages]
    result = []
    for package in packages:
        record = run([dpkg_query, "-W", "-f=${Status}|${Version}", package])
        if record.returncode == 0 and record.stdout.startswith("install ok installed|"):
            result.append({"package": package, "status": "installed", "version": record.stdout.split("|", 1)[1].strip()})
        else:
            result.append({"package": package, "status": "available"})
    return result


def install_packages(packages: list[str]) -> tuple[bool, str]:
    invalid = sorted(set(packages) - ALLOWED_PACKAGES)
    if invalid:
        return False, "Refused unapproved package: " + ", ".join(invalid)
    if not packages:
        return False, "No packages selected"
    pkexec = shutil.which("pkexec")
    apt_cache = shutil.which("apt-cache")
    apt_get = "/usr/bin/apt-get"
    if not pkexec or not apt_cache or not Path(apt_get).is_file():
        return False, "APT/Polkit Debian package tools are unavailable"
    for package in packages:
        policy = run([apt_cache, "policy", package])
        if policy.returncode != 0 or "Candidate: (none)" in policy.stdout:
            return False, f"No Debian Trixie candidate available for {package}"
    result = run([pkexec, apt_get, "install", "--yes", "--no-install-recommends", "--", *packages], timeout=1800)
    message = (result.stderr or result.stdout or "No package operation details returned").strip()
    return result.returncode == 0, message[-4000:]


def main() -> int:
    parser = argparse.ArgumentParser(description="ISO-X Debian hardware package manager")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    install = sub.add_parser("install")
    install.add_argument("packages", nargs="+")
    args = parser.parse_args()
    if args.command == "status":
        try:
            packages = recommendations()
        except RuntimeError as error:
            print(error, file=sys.stderr)
            return 1
        for record in package_status(packages):
            print(f"{record['package']}: {record['status']}" + (f" {record.get('version','')}" if record.get("version") else ""))
        return 0
    success, message = install_packages(args.packages)
    print(message)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
