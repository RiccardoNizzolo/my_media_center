# Family Cinema

An experimental installer for an Ubuntu mini PC connected to a TV. It combines
**a unified Tk title launcher**, **Google Chrome**, a **G10S keyboard-remote adapter**,
**Remapad** for optional gamepads, and a local parental controller.

Target: **Ubuntu 24.04 LTS Desktop, amd64, GDM3**. Install from an existing
password-protected administrator account. The installer does not run on this
repository's macOS development host; `--dry-run` and the Python tests do.

**This is a supervised prototype.** Netflix/Prime/YouTube playback and complete
remote navigation require testing on the target hardware. Chrome URL policies
cannot guarantee that a streaming website plays only approved titles. Approved-title
playback opens catalogued URLs directly without a PIN; Parent mode browsing requires the PIN.

## Install

Keep the complete repository together; the installer loads `src/`, `config/` and `extension/`.
Alternatively, extract the prepared `dist/family-cinema-installer.tar.gz` bundle
on Ubuntu and enter the extracted `family-cinema/` directory.
From the repository directory on the Ubuntu machine:

```bash
# Inspect the proposed changes; this works without sudo and changes nothing.
bash install-family-cinema.sh --dry-run

# Check Ubuntu, architecture, GDM, invoking administrator and conflicting paths.
sudo bash install-family-cinema.sh --check

# Install and enter a new 6–8 digit parent PIN when prompted.
sudo bash install-family-cinema.sh

# Reboot when convenient; the installer never reboots the machine itself.
sudo reboot
```

The installation creates `family-media` with a random password and no privileged
group memberships. GDM automatically opens its dedicated X11/Openbox media session.
Existing administrator accounts retain their passwords and desktops. The parent
PIN grants a temporary streaming session; it does not grant Ubuntu privileges.

**Chrome policies are machine-wide.** Restrictions and both managed remote extensions
apply to every Chrome profile, including administrators. Use Firefox for the
administrator desktop on this prototype. The installer refuses pre-existing Chrome
policy files instead of merging unrelated management settings.

Options:

| Flag | Effect |
| --- | --- |
| `--dry-run` | Print planned changes; no downloads, writes, or target validation. |
| `--check` | Validate the actual Ubuntu target; make no changes. |
| `--no-autologin` | Preserve/restore the original GDM configuration. To log in manually, set a password with `sudo passwd family-media` and choose the Family Cinema session. |
| `--with-docker` | Install Ubuntu's `docker.io` and `docker-compose-v2`, or retain existing Docker CE; enable Docker. The media account is never added to its group. |
| `--rollback` | Disable the media session, restore original login integration, remove the Chrome policy. Retain packages, account, catalog and provider profile. |

Flex Launcher's downloaded amd64 package is checked against a pinned SHA-256 and
its package identity/version. The checksum was obtained from the upstream HTTPS
release on 2026-12-20; it is not an independent publisher signature. Chrome uses
Google's current official HTTPS `.deb`, with package name/architecture checks; this
bootstrap package is not version/hash pinned. Its package-managed update setup is
retained. Remapad is installed and updated by Chrome Web Store. The G10S adapter is
built from this repository and installed through a local-file Chrome update policy;
it has no server or external service. Its signing key stays in the root-only private
directory. Reinstallation keeps its identity and advances its version when its
source changes. Record versions and repeat acceptance checks after updates.

## First use and controls

1. Plug in the **G10S USB receiver**. Turn air-mouse mode off for arrow navigation.
   No gamepad mapping is needed for this remote.
2. Select **Parent mode → G10S remote help** and enter the PIN. Allow Chrome time
   to install its managed extensions on first launch, then reopen help if necessary.
   A keyboard/mouse can open `chrome://policy` in this setup window to check errors.
3. Exit with **F10** or a working remote Home key. Open each provider through
   Parent mode and sign in using the air mouse and a physical keyboard as needed.
   Provider sessions persist in the media account's Chrome profile.
4. With air mouse off, use arrows to move the cyan selection between links,
   cards and buttons; **OK/Enter** activates it. Select a search input and press OK
   for the on-screen search keyboard. Select **Search** when finished.
5. Test profiles, rows, search, subtitles, playback and returning to the launcher
   using the actual G10S. See [the acceptance checklist](docs/acceptance.md).

For a separate **gamepad**, use **Parent mode → Gamepad setup**. Configure Remapad's
Netflix/Prime Collection Nav presets, D-pad Navigate directions, Select / Click and
Close Browser Tab. Keep broad Browser Navigation Mode off during restricted-mode
experiments. This configuration is separate from the G10S adapter.

| Surface | Controls |
| --- | --- |
| Title launcher | Left/right switches between titles and controls; Up/down moves within the list. Enter/A selects; Esc/B goes back. |
| PIN and message screens | Arrows or D-pad/left stick; Enter/A selects; Esc/B cancels. Digits can also be typed directly; select OK to submit. SDL-supported gamepads are detected while the dialog is open. |
| Provider browsing | G10S arrows move the cyan selection; OK/Enter activates; Back (`Escape`, `BrowserBack` or non-editing `Backspace`) closes a recognized dialog or navigates back. |
| Search keyboard | Arrows + OK choose letters; Search submits; Back/Escape closes. A Back key emitting Backspace deletes a character. Physical typing also works. |
| Video player | Native site arrow shortcuts; OK toggles play/pause. Use the air mouse for subtitle/audio controls; a keyboard's Tab enables navigation among player controls. |
| Stop playback and relock | F10 or a remote Home button that emits `XF86HomePage` or `XF86Back` (observed on the target G10S); a mapped Remapad close-tab action also ends the session. |
| Administrator desktop | Press F9 from any screen, or select Main account (F9); choose your account and authenticate with its Ubuntu password. |
| Restart PC | Press F12 or select Restart (F12). Select Restart in the confirmation; Cancel is selected initially. Save work in other accounts first. |
| Recovery | Ctrl+Alt+F3, then authenticate with the administrator account. |

**G10S scope:** the bundled adapter supplies browser arrow navigation for Netflix,
Prime Video and YouTube using visible page controls. Automated browser fixtures
pass, but actual provider layouts, login screens, carousels and subscription playback
still need hardware acceptance. Use the gyro/air mouse for unrecognized controls,
CAPTCHA, sign-in or account dialogs. Search keyboard entry is limited to recognizable
search fields; passwords retain native editing. Voice input and HDMI-CEC are not
configured. G10S variants can emit different Home/Back keys; verify the key codes
on the target instead of assuming every variant matches. Volume keys depend on
the target desktop/audio mapping and are not configured by this prototype.

The target remote's Home button emits `XF86Back`, so Openbox reserves that key
globally for returning to the launcher and relocking, just like F10. Any other
button emitting the same key will also relock instead of navigating back.
Use the target remote's **Del** button (`Backspace`, keysym `0xff08`) to close a
recognized dialog or go back through browser history. In a text field or the
on-screen search keyboard, Del deletes a character instead.

Parent mode lasts **30 minutes from successful authentication**, regardless of
activity. Exiting Chrome, pressing F10, switching users, timing out, or restarting
the controller closes media-user Chrome and restores deny-all URL policy. A client
that stops renewing its lease is closed after 15 seconds. Approved playback, when
launched from the approved list, has a six-hour maximum lease.

Browser termination is forceful so stuck playback cannot keep a parent session
running. Provider cookies normally persist, but crash recovery and reauthentication
must be checked. Chrome uses `--password-store=basic` to avoid a desktop-keyring
unlock prompt in the passwordless session; the private home directory protects the
profile from other ordinary OS users, not from someone running as `family-media`.

## Upgrade and new controls

Extract the updated `dist/family-cinema-installer.tar.gz` on the Ubuntu PC and run
`sudo bash install-family-cinema.sh` from its `family-cinema/` directory, using your
normal administrator account. Reboot after installation to load the new shortcuts.
The installer preserves your PIN, provider sign-ins and existing catalog.

**F9** opens the Ubuntu account chooser even from Netflix. **F10** returns to the
launcher. **F12** opens a remote-friendly restart confirmation. The launcher also
has **Main account (F9)** and **Restart (F12)** tiles. Main-account access still
requires the Ubuntu password. If GDM cannot switch, use Ctrl+Alt+F3 recovery.

Restart permission is limited to the active local media account and permits
restarting when other accounts are logged in. Application shutdown inhibitors
remain effective. Rollback removes the installed permission rule. See the
[logind authorization reference](https://www.freedesktop.org/software/systemd/man/latest/org.freedesktop.login1.html).

The first installation or upgrade with this version imports six entries from
`config/starter-catalog.json`: Bluey Official Channel and these verified Netflix names:

- [Daniel Tiger](https://www.netflix.com/it/title/70278879)
- [Pimpa](https://www.netflix.com/it/title/81104308)
- [Pallino e le meraviglie della barriera corallina](https://www.netflix.com/it/title/81276049)
- [Secrets of Squirrels](https://www.netflix.com/it/title/81577604)
- [La mamma ghepardo](https://www.netflix.com/it/title/81457245)

Reinstallation replaces the previous generated ID labels with these names, preserves
custom names and IDs, and does not restore deleted entries.

Netflix `browse?jbv=ID` links identify catalogue titles; genre and tracking
parameters are removed. Daniel Tiger and Pimpa now open a local episode list:
selecting an episode launches its verified `/watch/EPISODE_ID` URL without a PIN.
This avoids sending the browser through the blocked Netflix browse page. Each list
currently covers the first 10 episodes exposed by Netflix's public title metadata,
not every season. These relationships and their source URLs are bundled in
`src/netflix-catalog.json`; the installer updates this root-owned file on upgrades.
The session permits only the verified episode URLs for the selected series, including
next-episode navigation within that list. Other episodes must be added explicitly.
A series ID is never assumed to be a playable episode ID. The two verified movies
Pallino and Secrets of Squirrels open their direct `/watch/ID` links. Unknown browse
links retain their original behavior and may still be blocked after a redirect.
Bluey opens a local list of 10 videos verified from the
[official channel](https://www.youtube.com/@BlueyOfficialChannel/videos), bundled
in `src/youtube-catalog.json`. Selecting a video launches its direct YouTube watch
URL without PIN, avoiding channel-page redirects. Only the selected video and
YouTube's consent page are allowed for that session. This is a fixed list, not the
channel's entire or automatically updated catalogue. Other channels still need
individual video entries or Parent mode.

YouTube watch pages default to a player that fills the Chrome kiosk screen, with
video proportions preserved and playback controls visible. No extra click is needed.
Escape/Back or F returns to the page view; F expands it again. Each new video starts
expanded. This uses full-window player styling rather than a browser fullscreen
permission prompt.


## Approved catalog

The main screen shows every approved title in one scrolling list, across Netflix,
Prime Video and YouTube, with provider images and large, wrapping title names.
Titles occupy the left two-thirds of the home screen. Parent mode, Main account,
Refresh titles and Restart occupy a separate list on the right. Use Left/Right to
switch lists, Up/Down or the D-pad to move within a list, and Enter/A to
select, and Esc/B to return. Images currently identify the provider, not the movie.
Selecting a whitelisted movie opens playback directly, without a parent PIN.
For supported series, select an episode from the local list first.
Parent mode remains a separate PIN-protected action for provider browsing.


### Manage the whitelist on the TV

Open **Parent mode → Configuration** and enter your PIN to add, rename or remove
approved titles. While browsing a title/series detail page in Parent mode, press
**F7** to open Configuration with the current URL and page title filled in. Review
the name and URL, then select **Add to whitelist**. Up/Down moves between controls;
Enter activates buttons. Use a keyboard for editing text. **Back to browsing**
returns to the provider; **F10** returns to the launcher and relocks.

Changes persist immediately and appear the next time you return to the approved
list. Duplicate URLs and unsupported pages show an error without adding anything.
Open a specific title before pressing F7; provider home/search pages are not valid
entries. Netflix title pages are converted to catalog links. Only bundled, verified
series have episode lists; adding an unknown series does not discover or approve
all its episodes. Individual watch URLs can still be added explicitly.

Configuration only works during the current PIN-authenticated parent lease. It
does not extend the 30-minute deadline. Install this updated package on Ubuntu to
register the local browser bridge; no network service is added. Reinstallation
preserves existing entries and the PIN.

From the administrator account, use real provider URLs:

```bash
sudo family-cinema add netflix 'Approved movie' 'https://www.netflix.com/watch/12345678'
sudo family-cinema add prime 'Approved series' 'https://www.primevideo.com/detail/B012345678'
sudo family-cinema add youtube 'Approved video' 'https://www.youtube.com/watch?v=EXAMPLE1234'
sudo family-cinema list
sudo family-cinema remove 1
sudo family-cinema pin
sudo family-cinema refresh
```

The sample IDs are placeholders. Prime IDs must contain 8–32 uppercase letters or
digits; replace `B012345678` with the actual ID. Netflix approvals use a
specific `/watch/ID`, including separate episode IDs. A Prime series detail URL
does not imply per-episode approval. The catalog limit is 500 entries. Title names
are display data; only validated numeric IDs are put in launch commands.

Administrator CLI catalog changes stop active media playback and relock. Parent Configuration edits keep the current parent session open. Select **Refresh titles**
on the TV to reload the unified title list. A normal reinstall preserves the catalog,
PIN and provider sessions.

Approved-title launch is always available; the previous `experimental-playback`
opt-in command has been removed. Legacy per-provider experimental flags no longer
block catalogued titles. The controller gives Chrome the selected URL exception
for the current launch. This does not establish per-title enforcement inside a
provider's single-page app: episode transitions and autoplay still need target-device
validation.

## Recovery and rollback

```bash
sudo family-cinema status
sudo systemctl status family-cinema.service
sudo journalctl -u family-cinema.service -b
sudo family-cinema force-lock
sudo systemctl restart family-cinema.service

# Run from this complete repository checkout.
sudo bash install-family-cinema.sh --rollback
sudo reboot
```

The installer saves the original GDM file at
`/etc/family-cinema/private/gdm-custom.conf.original`. Its private installation
state stores original bytes for other integration files. Reinstall and rollback
refuse to overwrite integration files edited outside the installer; preserve and
reconcile those edits first. AccountsService may update unrelated user metadata;
those changes are preserved on reinstall while session-field changes are checked.
Failed installation restores GDM where possible and
disables the media session; rerun the installer to resume or use rollback.

Rollback is intentionally partial: apt packages, optional Docker, the media account,
its home, application files and the private SQLite catalog remain. Docker workloads
are not stopped or removed. The installed media session is disabled before Chrome
restrictions are removed. A failed/interrupted rollback should be rerun and followed
by a reboot. If the machine lost power during installation, use the protected admin
account or text console to retry; never delete the private backup directory first.

## Implementation and verification

| Path | Responsibility |
| --- | --- |
| `install-family-cinema.sh`, `src/install.py` | Preflight, packages, account, GDM integration, persistent backups, rollback. |
| `src/common.py` | URL validation, SQLite catalog, PIN records, Chrome policy and Flex menus. |
| `src/core.py` | Root controller, local peer-checked socket, leases, administrative CLI. |
| `src/client.py` | Unprivileged PIN UI, controller-aware browser lifecycle, SDL gamepad input. |
| `config/`, `src/session.sh` | systemd service, X11/Openbox session and global exit keys. |
| `extension/`, `src/extension_package.py` | G10S browser navigation, search keyboard, local CRX packaging and update manifest. |
| `tests/` | Unit and simulated installer lifecycle tests, browser fixtures, optional headless Tk checks. |

```bash
python3 -m unittest discover -s tests -v
bash -n install-family-cinema.sh src/session.sh
bash install-family-cinema.sh --dry-run

# Development checks only; Node/Playwright are not installed on the media PC.
npm ci --ignore-scripts
npx playwright install chromium
npm test

# Rebuild the portable bundle after changing installer sources.
python3 scripts/build-installer.py
```

These checks do not substitute for installing on Ubuntu with a TV and real provider
accounts. See [acceptance.md](docs/acceptance.md) for what remains unverified, and
[implementation-notes.md](docs/implementation-notes.md) for deliberate differences
from the draft specification.

Upstream references: [Flex Launcher](https://github.com/complexlogic/flex-launcher),
[Remapad](https://github.com/Shin-Aska/remapad),
[Chrome policy format](https://support.google.com/chrome/a/answer/9942583),
[Linux extension management](https://support.google.com/chrome/a/answer/7517525),
[local-file extension updates](https://chromium.googlesource.com/chromium/src/+/main/components/policy/resources/templates/policy_definitions/Extensions/ExtensionInstallForcelist.yaml),
[Chromium URL policy limitations](https://chromium.googlesource.com/chromium/src/components/policy/+/ed128c77b3eab98ea94b20a49c06de41f9d87a7d/resources/templates/policy_definitions/Miscellaneous/URLBlocklist.yaml).
