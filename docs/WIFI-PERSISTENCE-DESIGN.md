# ISO-X Wi-Fi and Live Persistence

## Current implementation

- The image installs NetworkManager, `network-manager-gnome`, and `wpasupplicant`.
- The live image configures NetworkManager's `keyfile` settings plugin and creates
  `/etc/NetworkManager/system-connections` as a root-owned directory with mode
  `0700`. NetworkManager keyfiles are therefore the intended system profile
  format; individual keyfile permissions must still be verified on a booted ISO.
- `nm-applet` and `nm-connection-editor` provide the current desktop network UI.
  The system-control helper also uses `nmcli --ask` and reads a supplied Wi-Fi
  password from stdin rather than putting it in the command arguments.
- The USB writer can create an ext4 partition labelled `persistence` containing
  `persistence.conf` with `/ union`. BIOS and UEFI persistence boot entries add
  the `persistence` live-boot parameter. Successful use of that entry should
  preserve system paths such as `/etc/NetworkManager/system-connections`.
- Optional encrypted persistence is created as LUKS2, labelled
  `isox-persistence`. The initramfs helper opens only that labelled LUKS device;
  its mapped ext4 filesystem is labelled `persistence` for live-boot discovery.

## Important limits not yet accepted

- The desktop's current connection workflow delegates to NetworkManager's UI.
  ISO-X does not yet verify, after saving a profile, that its keyfile is
  system-wide, has autoconnect enabled, stores the secret (rather than using an
  agent-only secret flag), and resides on the mounted persistence overlay.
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
