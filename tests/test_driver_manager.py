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


def test_pci_detection_reports_missing_lspci(monkeypatch):
    module = load_module()
    monkeypatch.setattr(module.shutil, "which", lambda _command: None)

    try:
        module.pci_text()
    except RuntimeError as error:
        assert "requires pciutils (lspci)" in str(error)
    else:
        raise AssertionError("missing lspci must not look like no matching hardware")


def test_pci_detection_reports_lspci_failure(monkeypatch):
    module = load_module()
    monkeypatch.setattr(module.shutil, "which", lambda _command: "/usr/bin/lspci")
    monkeypatch.setattr(
        module,
        "run",
        lambda *_args, **_kwargs: module.subprocess.CompletedProcess(
            ["lspci", "-mm", "-k"], 1, stdout="", stderr="PCI access denied"
        ),
    )

    try:
        module.pci_text()
    except RuntimeError as error:
        assert "PCI access denied" in str(error)
    else:
        raise AssertionError("lspci failure must be surfaced")


def test_nvidia_devices_recommend_the_debian_driver(monkeypatch):
    module = load_module()
    monkeypatch.setattr(module, "pci_text", lambda: "01:00.0 VGA compatible controller: NVIDIA Corporation")
    monkeypatch.setattr(module, "cpu_vendor", lambda: "")

    packages = module.recommendations()

    assert "nvidia-driver" in packages
    assert "firmware-misc-nonfree" in packages
    assert set(packages) <= module.ALLOWED_PACKAGES


def test_nvidia_driver_install_uses_apt_candidate_and_polkit(monkeypatch):
    module = load_module()
    calls = []

    monkeypatch.setattr(
        module.shutil,
        "which",
        lambda command: f"/usr/bin/{command}" if command in {"pkexec", "apt-cache"} else None,
    )
    monkeypatch.setattr(module.Path, "is_file", lambda _path: True)

    def fake_run(argv, timeout=30):
        calls.append((argv, timeout))
        if argv[0].endswith("apt-cache"):
            return module.subprocess.CompletedProcess(argv, 0, stdout="Candidate: 535.183.01\n")
        return module.subprocess.CompletedProcess(argv, 0, stdout="installed\n")

    monkeypatch.setattr(module, "run", fake_run)

    success, message = module.install_packages(["nvidia-driver"])

    assert success
    assert message == "installed"
    assert calls == [
        (["/usr/bin/apt-cache", "policy", "nvidia-driver"], 30),
        (
            [
                "/usr/bin/pkexec",
                "/usr/bin/apt-get",
                "install",
                "--yes",
                "--no-install-recommends",
                "--",
                "nvidia-driver",
            ],
            1800,
        ),
    ]
