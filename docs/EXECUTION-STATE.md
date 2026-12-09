# ISO-X Execution State

This is a continuation note, not a completion or release claim.

## Real-hardware plan delivery

- Added `docs/REAL_HARDWARE_TEST_PLAN_AR.md` with guarded manual acceptance
  steps for USB persistence/LUKS2, BIOS/UEFI, Wi-Fi secret/autoconnect checks,
  reboot persistence, Bluetooth/audio, desktop shortcuts, settings, store,
  installation, printing, and privacy-conscious failure logs.
- The plan is installed into the target image under
  `/usr/share/doc/iso-x/REAL_HARDWARE_TEST_PLAN_AR.md`; the English and Arabic
  READMEs link to it. Its presence does not indicate that hardware tests ran.
- Full project-venv pytest: **88 passed, 6 subtests passed**. USB persistence,
  mocked LUKS2, and USB validation scripts passed. Changed build-script shell
  syntax, ShellCheck (excluding the pre-existing host-dependent SC1091
  `/etc/os-release` informational diagnostic), XML, desktop entries, and
  `git diff --check` passed.
- GTK/Xvfb acceptance passed **3 consecutive full runs**, each passing all 13
  independent GUI cases. Two earlier attempts in this pass failed transiently
  during text-input and launcher window discovery; the successful triple-run
  and complete source-check runner provide fresh green evidence, but those
  intermittent discovery failures remain a reliability risk worth monitoring.
- The complete `scripts/run-source-checks.py` runner passed with the project
  virtualenv and `ISOX_GTK_TEST_PYTHON=/usr/bin/python3`: pytest, smoke,
  source/build contracts, USB persistence, mocked LUKS2, writer validation,
  QEMU validation, GTK runtime, shell syntax/ShellCheck, desktop entries, XML,
  and diff checks all passed. System Python alone cannot run pytest because
  pytest is absent there.
- No USB or block device was written, no ISO was built, and no push was made.

## Workspace at this checkpoint

- Repository: `/workspaces/ISO-X`
- Branch: `feature/isox-cachyos-build-and-runtime`
- HEAD at inspection: `5a13a66` (`Fix XFCE desktop acceptance and add driver manager`)
- The worktree was clean before this task; no prior work was overwritten.

## Completed in this pass

- Inspected branch/worktree status, USB writer, Live persistence setup, LUKS
  initramfs scripts, NetworkManager hook, package list, related tests, and CI
  acceptance reporting.
- Fixed parsing of escaped delimiters in NetworkManager's terse output for
  device status, Wi-Fi scan results, saved Wi-Fi profiles, and VPN profiles.
  This preserves SSIDs/profile names containing `:` or `\`, including Unicode
  and Arabic names.
- Added regression tests for Arabic/Unicode SSIDs and escaped colon/backslash
  characters.
- Added `docs/WIFI-PERSISTENCE-DESIGN.md` to document the implemented path and
  separate source-level evidence from unperformed boot/hardware acceptance.
- Compared the checked-in CachyOS 261123 package list and extracted Plasma
  applet configuration with ISO-X source configuration, and recorded evidenced
  comparisons and unverified gaps in `docs/ISOX-CACHYOS-COMPLETE-PARITY.csv`.
- Changed the ISO-X applications launcher to open directly to all eligible
  installed desktop entries in a scrollable list. It no longer requires
  pressing "More" repeatedly to enumerate the full catalog; search, refresh,
  favorites, and real desktop-entry launch remain available.
- Extended the Xvfb GTK test to check direct full-catalog display, mouse-wheel
  scrolling, search, refresh, dismissal, and mouse launch.
- Added this execution checkpoint for continuation.

## Verification

- Focused Python tests after changes:
  `pytest -q tests/test_system_control.py tests/test_build_contracts.py tests/test_source_config.py`
  — **30 passed** after the launcher change.
- Full pytest suite — **86 passed, 6 subtests passed** after the launcher change.
- `xmllint` on Openbox/XFCE configuration, `desktop-file-validate` on desktop
  entries, and `git diff --check` — **PASS**.
- Isolated Xvfb/Openbox runtime test combining the application launcher and
  native window management — **PASS**. It verifies actual mouse-wheel movement
  in the list, real Desktop Entry launch, minimize/maximize/restore, geometry,
  and window close.
- Isolated launcher acceptance repeated **3 consecutive times** successfully.
- Isolated native window controls passed: minimize, maximize/restore, close,
  titlebar double-click, Alt+F4, and resize by dragging all four edges and
  four corners.
- The complete GTK runtime suite still intermittently fails the minimize-state
  assertion when run after the other X11 exercises; cleanup can time out and
  mask the original assertion. Isolated window management passes. Diagnose
  this test-order/runtime instability before claiming the full GUI suite green.
- USB persistence image, mocked LUKS initramfs, and USB writer validation
  scripts — **passed**.
- The earlier full source-check runner passed all checks except GTK/Openbox;
  that run predates the full-catalog launcher change. The latest isolated GUI
  test passes but does not replace rerunning the full source-check runner.
- The workspace venv initially lacked Pillow and PyYAML; both were installed
  after those missing-dependency failures. The GTK test uses system Python
  because the venv lacks PyGObject.
- Current parity matrix has 36 feature rows and 18 columns, including an
  explicit `Parity Status` field. It distinguishes complete, incomplete,
  absent and unverified functionality; no row is marked complete.
- No ISO was built, and no USB reboot or physical Wi-Fi acceptance was run.

## GTK runtime stabilization follow-up

- Each GUI scenario now runs in its own `xvfb-run` server and Openbox process;
  this prevents windows, focus, and XKB state from earlier scenarios leaking
  into later assertions.
- The GTK text-input scenario initializes its Arabic/English XKB layout itself
  rather than relying on the preceding keyboard-layout scenario.
- Launcher window discovery waits for the mapped visible window and, on
  failure, reports process status, matching windows, the window-manager list,
  and launcher stderr.
- The full GTK runtime script passed **3 consecutive runs**; each run passed
  all **13 isolated GUI scenarios**. The repository source-check runner also
  passed its `gtk-window-runtime` check.
- Full pytest: **86 passed, 6 subtests passed**. USB persistence image,
  mocked LUKS initramfs, and writer validation checks all passed again.
- The complete `scripts/run-source-checks.py` run passed every check, including
  Python compilation, pytest, smoke/build/source contracts, USB/LUKS, QEMU
  validation, GTK runtime, shell syntax and ShellCheck, desktop-file
  validation, XML/SVG validation, and `git diff --check`.
- These are source/simulation results only; physical USB, Wi-Fi, Bluetooth,
  and ISO build acceptance remain unverified.

## Reference inventory expansion

- Expanded `docs/ISOX-CACHYOS-COMPLETE-PARITY.csv` from 26 to 36 feature rows,
  keeping all existing rows and adding explicit status labels.
- Added evidence-bounded entries for screen locking, appearance, Thunar
  context actions, privilege/firewall/audit coverage, printing, terminals,
  archives, backup/restore, user/locale/time workflows, and service/monitoring
  behavior.
- Sources examined include the CachyOS package snapshot, extracted `/etc/skel`
  KDE configuration, systemd service links, ISO-X package list, desktop XML,
  and current runtime tests. The matrix treats those files as static evidence,
  not proof that the reference or ISO-X UI was run.
- The new rows explicitly mark backup/recovery as absent where no equivalent
  workflow is present, and mark device/image-dependent behavior unverified.
- README now links to the matrix and defines the four parity-state labels.
- CSV validation: **36 feature rows, 18 consistent columns**: 18 incomplete,
  16 unverified, 2 not present, 0 complete.

## Openbox network and audio shortcuts

- Added Openbox `Super+N` and `Super+B` bindings for NetworkManager's
  connection editor and Blueman's device manager; both applications are
  included in the ISO-X package list.
- Added `XF86AudioRaiseVolume`, `XF86AudioLowerVolume` and `XF86AudioMute`
  bindings to the already packaged `isox-system-control audio` commands.
- Added focused tests that parse the Openbox XML, verify the called commands
  are staged with their required packages, and exercise each WirePlumber
  `wpctl` argument through the helper.
- Focused system-control/build-contract tests: **32 passed**. Full pytest:
  **88 passed, 6 subtests passed**. The 13-scenario GUI suite passed three
  consecutive runs after this configuration change.
- Xvfb on this host does not expose physical XF86 multimedia key events, so
  the key-event dispatch itself is **not hardware-verified**. The XML mapping
  and real helper command selection are tested; the physical-key path remains
  in the hardware plan.
- XFCE's independent custom-shortcut configuration and physical device
  operation remain incomplete; these changes apply to Openbox.
- The complete source-check runner passed again after these changes, including
  pytest, USB persistence, mocked LUKS, writer validation, GUI, ShellCheck,
  desktop-file, XML/SVG and workflow checks.

## Remaining high-priority work

1. Add an end-to-end guest test that boots a persistence-enabled USB image,
   verifies a NetworkManager system keyfile is on the persistent overlay, then
   shuts down and reboots the same image to confirm autoconnect settings and
   secret persistence. Include the LUKS2 variant and fail safely if persistence
   cannot be opened.
2. Make the desktop explicitly communicate whether persistence is active and
   verify saved profiles' system-wide/autoconnect/secret-storage properties;
   do not claim a profile is durable merely because NetworkManager lists it.
3. Run all source checks, then build and test BIOS/UEFI/QEMU on a Debian 13
   Trixie build host meeting the builder's documented resource requirements.
4. Continue the source inventory beyond the inspected package list, extracted
   skeleton and selected systemd links; verify additional reference archives,
   configurations and service dependencies before treating the inventory as
   exhaustive.
5. Continue runtime testing on the target Debian 13 image; the full GTK
   acceptance script now passes in isolated Xvfb sessions, but that is not
   equivalent to acceptance on the built ISO.
6. Add complete Bluetooth UI/device acceptance and explicit active-persistence
   status; package presence and an applet launch are not proof of working
   hardware controls.

## Environment limitations observed

- Host OS: Ubuntu 24.04.5 (Noble), not the required Debian 13 Trixie build host.
- The workspace filesystem had about **1.6 GiB free**, below the ISO builder's
  20 GiB minimum. `/tmp` had about 39 GiB free.
- `qemu-system-x86_64`, `xorriso`, and `mksquashfs` were present; `lb`,
  `debootstrap`, and `nmcli` were not found in PATH.
- These constraints prevented a local live-build/ISO and live NetworkManager
  acceptance run. Do not mark ISO build, Wi-Fi persistence across reboot, or
  LUKS boot as verified on this evidence.

## Resume commands

```sh
/workspaces/ISO-X/.venv/bin/python -m pytest -q tests/test_system_control.py tests/test_build_contracts.py tests/test_source_config.py
bash tests/test_write_usb_persistence.sh
bash tests/test_luks_persistence.sh
bash tests/test_write_usb_validation.sh
```

Use the repository's complete source-check runner before changing build or
release status. Build only on a supported Debian Trixie host with adequate free
space; never use a real disk or USB for destructive acceptance tests without
explicit operator confirmation.
