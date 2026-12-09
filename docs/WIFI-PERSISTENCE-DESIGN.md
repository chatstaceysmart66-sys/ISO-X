# ISO-X Wi-Fi and Live Persistence

## Current implementation

- The image installs NetworkManager, `network-manager-gnome`, and `wpasupplicant`.
- The live image configures NetworkManager's `keyfile` settings plugin and creates
  `/etc/NetworkManager/system-connections` as a root-owned directory with mode
  `0700`. NetworkManager keyfiles are therefore the intended system profile
  format; individual keyfile permissions must still be verified on a booted ISO.
- `app/isox_wifi_panel.py` is the XFCE/Openbox tray UI and uses the Debian
  NetworkManager CLI through `app/isox_network.py`; `nm-connection-editor`
  remains available for advanced profile editing. The stock `nm-applet`
  autostart is masked to avoid showing two competing network icons.
- New profiles are created with empty `connection.permissions`, autoconnect
  enabled, and system-owned PSK flags (`0`). The supplied password is sent to
  `nmcli --ask` over stdin, never in the command arguments. The helper verifies
  the profile flags and that NetworkManager can retrieve the saved secret.
- The USB writer can create an ext4 partition labelled `persistence` containing
  `persistence.conf` with `/ union`. BIOS and UEFI persistence boot entries add
  the `persistence` live-boot parameter. Successful use of that entry should
  preserve system paths such as `/etc/NetworkManager/system-connections`.
- Optional encrypted persistence is created as LUKS2, labelled
  `isox-persistence`. The initramfs helper opens only that labelled LUKS device;
  its mapped ext4 filesystem is labelled `persistence` for live-boot discovery.

## Important limits not yet accepted

- The new profile creation path verifies system-wide permissions, autoconnect,
  system-owned PSK flags, and secret availability through NetworkManager. It
  does not inspect the root-only keyfile path directly from the user session;
  final file ownership and placement on a persistence overlay still require
  booted-image acceptance.
- The `saved-wifi` helper reports profiles known to NetworkManager; it does not
  prove that a profile survives shutdown or is stored on the USB persistence
  filesystem. There is no verified UI warning for a Live session without
  persistence.
- The existing USB persistence test creates a temporary disk image and checks
  the partition table, filesystem label, `persistence.conf`, and a marker after
  a simulated reopen. It does not boot a guest from that USB image or exercise
  NetworkManager.
- The LUKS initramfs test uses mocked block-device and `cryptsetup` commands. It
  does not prove that an actual initramfs prompts, unlocks, and hands the mapped
  filesystem to live-boot in the required order.
- No real Wi-Fi adapter, AP, or physical USB reboot cycle was available during
  this work. Those outcomes remain `NOT_RUN`, not `VERIFIED`.

## Required acceptance before claiming Wi-Fi persistence

1. Boot a built ISO from a disk image with a real ext4 persistence partition.
2. Save a test network using the desktop UI; inspect the resulting keyfile
   without printing its secret, and verify root ownership, restrictive file
   mode, system-wide permissions, autoconnect, and a stored-secret flag.
3. Verify that the persistence partition is mounted as the live overlay and
   that the keyfile is on that overlay, not only in the ephemeral root.
4. Shut down the guest cleanly, boot the same image again, and confirm the
   profile is loaded and autoconnect is attempted without entering the PSK.
5. Repeat for two profiles, profile deletion, no-persistence boot, and the
   encrypted LUKS2 path. Keep passwords out of logs and test artifacts.
6. Separately test the same USB on compatible physical Wi-Fi hardware. QEMU
   cannot establish hardware/firmware compatibility.
