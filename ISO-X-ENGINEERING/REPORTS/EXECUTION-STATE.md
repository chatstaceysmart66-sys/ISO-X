# ISO-X execution state

Updated: 2026-12-08

## Current checkpoint

- Branch: `feature/isox-cachyos-build-and-runtime`
- Source commit under validation: `6522c661f4e974f07cde70d04f9af89a0b61545b`
- Current GitHub Actions run: [48148470569](https://github.com/chatstaceysmart66-sys/ISO-X/actions/runs/48148470569)
- Final run status: `build` and `source-check` succeeded; BIOS and UEFI QEMU acceptance both failed; `promote` was skipped.
- Latest candidate: `ISO-X-0.4.0-ci-48148470569-1.iso`; uploaded to Actions artifact `ISO-X-0.4.0-ci-diagnostic-candidate-48148470569-1`.
- Candidate size: 2,807,562,240 bytes.
- Candidate SHA-256: `331550b0e542d5d719bf385a329e1c666091962b2f90c8f8cbe3c6c693856eff`.
- Candidate is explicitly a CI diagnostic, not a release. Do not treat it as a final or fully tested ISO until both QEMU jobs and functional checks complete.
- QEMU evidence for both firmware modes shows Debian kernel, initramfs, and systemd booted to the tty; each timed out after 600 seconds without the CI desktop marker. The captured BIOS screen showed the XDG user-directory rename prompt rather than a verified ISO-X shell.

## Completed and evidenced

- Build ran inside Debian Trixie; the evidence records `live-build 1:20250505+deb13u1`, `xorriso 1.5.6-1.2+b1`, and Debian Trixie QEMU/OVMF packages.
- ISO structural validation passed: PVD, El Torito BIOS, El Torito UEFI, and isohybrid system area.
- The candidate ISO and compact build-evidence bundle are available from the Actions run above; no ISO was added to Git.
- Source-check passed in this run. Previous local source run: 79 tests passed and 6 shell subtests passed.
- Source-check evidence downloaded from this run records 79 pytest tests passed, all listed validators passed, and no skipped validator in the report.
- NVIDIA driver-manager gap progressed: `nvidia-driver` is now an explicitly approved Debian package and is recommended on NVIDIA PCI detection; install still requires an available APT candidate and uses the existing Polkit-authorized APT path. Focused tests pass (4/4). This does not verify driver installation or operation on an NVIDIA GPU.
- Added a GTK driver-manager window, a launcher exposed in ISO-X Welcome and the XFCE application menu, build staging, and tests for recommendation, install gating, and the UI transaction. Focused build/integration tests pass (26/26); the GUI install path was exercised under Xvfb using a controlled backend, not a real package transaction.
- QEMU failure analysis found that the old readiness gate accepted only Openbox/tint2 despite LightDM selecting XFCE, the ISO-X shell was launched only by Openbox autostart, and the gate timed out after 120 seconds (systemd killed it after 180 seconds) although the TCG guest took over three minutes to reach a usable desktop. The fix adds XFCE shell autostart, accepts XFCE or Openbox, suppresses the first-login XDG directory-renaming prompt, extends the probe/service limits to 300/360 seconds, and emits LightDM/session diagnostics on failure. The updated guest path remains unverified until a fresh Actions/QEMU run.
- Driver probing now returns an explicit error when `lspci` is unavailable or fails rather than presenting an empty recommendation list as successful detection.
- Latest local validation after these changes: `pytest -q` passed 84 tests and 6 subtests; `tests/smoke.sh` passed all 27 tests and its source/configuration checks; desktop readiness tests, ShellCheck, desktop-file validation, `git diff --check`, and Pylance syntax checks passed.
- Previous run `48134496861` built an ISO and passed source/structural checks, but failed while finalizing the Actions artifact upload; it did not provide QEMU evidence. Run `48148470569` now has an uploaded candidate.
- Existing changes on this branch include XFCE/Openbox setup, system-control commands, USB persistence/LUKS support, initramfs integration, and tests for those paths.

## Tagged HTML reference

- `iso-x 22.html` is a tracked visual desktop prototype, copied to `design/reference/iso-x-reference.html`; it contains simulated UI interactions and is not an implemented OS control surface.
- The reference mapping and design documentation identify it as design input. Do not count its terminal, quick toggles, settings, app store, or other prototype interactions as implemented features, and do not package it as the live desktop.
- The actual system implementation and integration must be verified independently.

## Remaining work / open verification

- Commit the reviewed source changes and the exact execution-state/matrix files on the development branch, push, then monitor the new source/build/BIOS/UEFI jobs and inspect evidence. No CI run has tested the uncommitted changes yet.
- Do not claim login, desktop interaction, networking, audio, package installation, installer, recovery, normal persistence, encrypted persistence across reboot, or hardware-driver coverage based only on ISO structural checks or a boot reaching a prompt.
- Continue feature work against `ISO-X-ENGINEERING/COMPARISON/PARITY-MASTER-MATRIX.csv`; retain unimplemented or untested rows and record evidence instead of marking them complete.
- Required further checks include persistence and LUKS2 through a guest reboot, installer on a disposable virtual disk, and concrete package/network/audio/desktop checks where the CI environment supports them.
- Hardware-specific behavior beyond emulated QEMU devices remains unverified until tested on representative real devices.
- The CI candidate is not a final release artifact; no final release has been created.
- The NVIDIA recommendation/install path is implemented and unit-tested, but actual package installation, module build, reboot, and NVIDIA rendering remain untested.

## Resume commands

```sh
git status --short --branch
gh run view 48148470569 --json status,conclusion,jobs
gh run watch 48148470569 --exit-status
gh run download 48148470569 --name isox-build-evidence-48148470569-1 --dir /tmp/isox-build-evidence-run2
```

After checking the run, update this file with the final job conclusions, test evidence, failures/fixes, and the next highest-priority parity gap. Keep ISO images and extracted CachyOS reference data out of Git.
