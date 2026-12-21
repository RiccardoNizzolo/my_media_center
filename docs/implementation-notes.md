# Implementation status — 2026-12-20

The original `family-cinema-specification.md` describes a hypothetical embedded
installer and contains historical “implemented” statuses. This repository now
contains the installer and separate supporting source files. This note records
the actual boundary; no hardware acceptance result is implied.

Deliberate changes from that draft:

| Area | Implemented behavior |
| --- | --- |
| Restricted playback | Catalogued URLs open directly without PIN. Parent browsing still requires PIN. FR-05 remains unestablished. |
| Locked policy | Deny-all between playback sessions. A currently selected approved URL is allowed only during a normal playback lease. |
| Parent scope | Only the selected provider's domains are opened; remote help and gamepad setup open their respective extension pages and Chrome policy inspection. |
| Session lifetime | Monotonic 30-minute parent deadline and 15-second heartbeat expiry. Experimental approved playback has a six-hour cap. |
| IPC | Adds `play` and `heartbeat`. PIN unlock takes a provider; responses include an opaque lease token. Late cleanup cannot close a newer session. |
| Navigation | G10S USB keyboard/mouse remote: local browser spatial navigation and search keyboard. Flex and Tk accept arrows; optional SDL/Remapad gamepad support. Live provider navigation and CEC remain unverified. |
| Extensions | Other extensions blocked; Remapad and the local G10S adapter force-installed. OpenSSL signs the local CRX3 package with a persistent root-only key; Chrome uses root-owned local-file update metadata with override_update_url. No unpacked extension, disabled browser sandbox or network listener. |
| Browser profile | Persistent user-owned profile; basic password store avoids keyring prompts. Its security relies on the OS account/home permissions. |
| Configuration | Modular repository sources, not a standalone self-contained shell file. |
| Download trust | Flex version/checksum pinned. Chrome current official HTTPS package is not pinned; package metadata is checked. Remapad follows store updates. |
| Rollback | Restore recorded original integration files; remove active Chrome policy and media session integration. Keep data, keys, account and packages. Refuse external edits to integration files; permit AccountsService changes outside managed session fields. |
| Docker | Optional Ubuntu-packaged Docker/Compose, retaining existing Docker CE if detected. |
| VacuumTube | Deferred. The default install uses Chrome for all providers, preserving one playback lifecycle. VacuumTube has its own profile/process and needs separate parental-control integration. |

No provider credentials are bundled. The controller does not decrypt, extract or
redistribute streams. Provider sites and their ordinary Chrome playback handle DRM.
Netflix/Prime playback quality remains provider/platform-dependent.

Openbox, X11 and Chrome kiosk mode are not a tamper-resistant account sandbox.
The prototype does not prevent arbitrary code running as the media account from
capturing input, reading that account's profile, or attempting alternate clients.
Machine-wide Chrome policy also affects administrators. Stronger confinement and
provider-supported entitlement controls remain separate work.

## Validation evidence

The development environment is macOS. Local automated checks cover pure Python
logic, socket framing via socket pairs, configuration generation, CRX packaging and
simulated installer transitions. Chromium fixture tests cover spatial selection,
search input/submission, dialogs, Back, mouse editing, dynamic cards and playback
key routing. These fixtures are not provider-page snapshots or DRM playback tests.
The downloaded Flex package's metadata and bundled sample
configuration were inspected. Ubuntu systemd/GDM, actual apt changes, DRM playback,
HDMI audio, real controller input and effective browser policy require the target
machine tests in `acceptance.md`, including managed installation of the local
extension in Linux Chrome. The optional Tk test requires a display and
Tkinter; CI supplies Xvfb on Ubuntu but is not claimed to have run until observed.

Observed locally on 2026-12-20: 43 Python checks passed, two Tk/display checks
skipped; eight Chromium browser-fixture checks passed. Shell syntax, Python/JS
syntax and installer dry-run passed. ShellCheck and the Ubuntu CI jobs have not
been observed running in this environment.

## December 21 usability upgrade

Main account (F9) and Restart (F12) are launcher actions and global Openbox keys.
Reboot uses logind with non-interactive authorization; a tracked polkit rule permits
only reboot/reboot-multiple-sessions for the active local family-media session.
It does not grant ignore-inhibit or general administrator privileges. The
confirmation defaults to Cancel. GDM switching continues to use gdmflexiserver.

The installer imports config/starter-catalog.json once with a transactional migration
marker. Existing URL entries retain custom names and IDs; generated Netflix ID labels are repaired from verified names; later deletion survives reinstall.
Netflix browse links retain jbv catalogue IDs. Known series use a local picker
backed by `src/netflix-catalog.json`; the controller validates the selected episode
against that series before granting its direct watch URL and the verified sibling
episode URLs. The data currently covers 10 publicly listed episodes each for Daniel
Tiger and Pimpa. Known movies use their direct watch URLs. No general Netflix browse
or watch wildcard is granted. YouTube
channel links allow only the channel page under the selected-URL policy.
The original specification's empty-catalog and watch-only input descriptions are
superseded by this upgrade. Approved-title launch now works without experimental opt-in or a PIN, as requested.

## Parent catalog configuration

Parent mode now grants catalog add/rename/remove operations through the same
peer-checked controller socket. Every operation requires the active parent lease
token and checks expiry first; playback leases cannot edit. The client passes the
lease to its Chrome process environment, and the unprivileged native host forwards
only catalog operations. No PIN is passed to Chrome. This retains the existing
limitation that code running as the media OS account is not a security boundary.

F7 opens an extension-owned confirmation page for the current tab. Provider content
cannot invoke mutation messages through the background worker. URL canonicalization,
name validation, duplicate handling and the 500-entry limit remain controller-side.
Catalog exports update immediately without broadening the current URL policy.
The installer tracks the native-host manifest for upgrade/rollback and restricts
its allowed origin to the packaged extension ID. The original specification's
root-CLI-only catalog management requirement is superseded by this change.

Native protocol: https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging


The graphical session now starts `client.py home` instead of Flex Launcher. Its
single scrolling list contains every catalogue row plus parent/system controls;
provider menus remain only inside Parent mode. The compatibility Flex menu points
to the same home screen. Returning from playback reloads catalogue data.

Bluey's installed `youtube-catalog.json` maps the approved channel to 10 verified
video IDs and readable names. The controller checks channel membership before
launching a direct watch URL; only that URL and YouTube consent are allowed. There
is no runtime scraping, whole-channel wildcard or automatic catalogue expansion.


Home uses two independently scrolling Tk lists with a 2:1 column ratio and separate
selection positions. Titles occupy the left column; parent/system actions remain
in the right column even when the catalogue is empty.

The YouTube-only fullscreen adapter expands the watch-page player to the kiosk
viewport. It preserves aspect ratio, removes ancestor clipping while active, and
restores styling on exit or navigation away. It does not depend on transient user
activation for requestFullscreen and does not change Chrome policies or autoplay.
