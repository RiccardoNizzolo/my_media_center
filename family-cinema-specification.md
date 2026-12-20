# Family Cinema — Technical Specification

**Version:** 0.1  
**Status:** Draft / proof of concept  
**Date:** 2026-12-20  
**Target platform:** Ubuntu 24.04 LTS Desktop (amd64), GDM3  
**Reference implementation:** [`install-family-cinema.sh`](./install-family-cinema.sh)

## 1. Purpose

Family Cinema turns an Ubuntu mini PC into a television-friendly media center for a household. The device starts directly into a restricted, passwordless media session. Users can select approved Netflix, Prime Video and YouTube titles from a single interface. A parent can enter a numeric PIN to temporarily access the providers' broader catalogs. Other Ubuntu accounts and services remain independently protected.

The central security objective is **default-deny access to non-approved content in the media session**. An approved-title launcher alone does not satisfy this objective: restrictions must also apply during playback and to alternative navigation paths.

The v0.1 installer implements the launcher, local catalog, operating-system account separation and a PIN-controlled mechanism. It does **not** establish that the streaming providers enforce title-level restrictions. The system must be treated as experimental until the release-gating tests in Section 12 pass.

## 2. Scope and priorities

| ID | Priority | Requirement | v0.1 status |
| --- | --- | --- | --- |
| FR-01 | Must | Boot into a media center without entering a password. | Implemented via GDM autologin; hardware test pending. |
| FR-02 | Must | Preserve separate password-protected Ubuntu accounts. | Implemented; integration test pending. |
| FR-03 | Must | Present Netflix, Prime Video and YouTube in one TV-friendly interface. | Implemented as provider submenus and approved-title tiles. |
| FR-04 | Must | Allow administrators to approve or remove individual titles. | Implemented through a root-only CLI. |
| FR-05 | Must | Prevent access to and playback of any non-approved title in restricted mode. | **Not established**; Chrome navigation policy is a prototype mechanism. |
| FR-06 | Must | Allow access to non-approved streaming titles after a numeric PIN. | PIN-controlled parent mode implemented; provider playback test pending. |
| FR-07 | Must | Automatically return to restricted mode. | Timed relocking and  termination implemented; integration test pending. |
| FR-08 | Must | Allow independent services and applications under protected accounts. | Ubuntu accounts retained; optional Docker installation. |
| FR-09 | Must | Recover administrator access if the media session fails. | GDM switch-user attempt, text-console fallback and rollback provided. |
| FR-10 | Should | Operate primarily with a remote, gamepad or directional controller. | Flex Launcher supports gamepad navigation; full PIN and playback navigation not verified. |
| FR-11 | Should | Maintain persistent provider login sessions without repeated sign-in. | Dedicated Chrome profile; provider-dependent behavior. |
| FR-12 | Must | Provide a reversible, repeatable installer for fresh Ubuntu via git repo | Installer and partial rollback implemented; fresh-install test pending. |
| FR-13 | Could | Manage the whitelist and settings from a phone or another computer. | Future phase; not implemented. |
| FR-14 | Could | Automatically retrieve posters, metadata and streaming availability. | Future phase; not implemented. |
| FR-15 | Could | Require a PIN for one specific unapproved title, then relock at playback end. | Future phase; v0.1 unlocks a broader provider browsing session. |

**Out of scope for v0.1:** a custom DRM player, offline downloads from commercial streaming services, subscription management, cross-provider search, automatic catalog synchronization, unrestricted general web browsing in parent mode, remote Internet administration, and support for other operating systems or CPU architectures. The project must not bypass DRM, redistribute protected video, or assume a provider offers an official title-whitelist API.

## 3. Users and access model

| Capability | Media user (`family-media`) | Parent (media session + PIN) | Ubuntu administrator |
| --- | --- | --- | --- |
| Enter media center | Automatic, no password | Same session | Optional switch to media session |
| Browse approved catalog | Yes | Yes | Yes, through media session or CLI |
| Browse broader streaming catalogs | Denied by design; enforcement unverified | Temporarily permitted | Yes |
| Modify whitelist | No | No | Yes, with `sudo` |
| Change parental PIN | No | No | Yes, with `sudo` |
| Access administrator desktop/files | No | No | Own account credentials |
| Manage OS and other services | No | No | Yes, with appropriate OS privileges |

Parent mode is a streaming authorization state, not an Ubuntu login or administrative privilege. The parental PIN must never unlock the administrator account or grant `sudo` access. The initial Ubuntu administrator account remains unchanged. Additional users and service accounts can be provisioned using ordinary Ubuntu administration; the installer does not create them automatically.

The media account is a standard user with an installer-generated random password, not a Linux account with an empty password. Passwordless use is achieved through graphical autologin. It must not belong to privileged groups such as `sudo`, `docker`, `lxd`, `disk` or `libvirt`.

## 4. Architecture

```mermaid
flowchart TD
    BOOT[Ubuntu boot / systemd] --> GDM[GDM3 autologin]
    BOOT --> CTRL[Root-owned parental controller]
    GDM --> SESSION[Dedicated X11 / Openbox session]
    SESSION --> FLEX[Flex Launcher]
    FLEX --> CLIENT[Unprivileged Python client]
    CLIENT -->|Approved catalog| CHROME[Google Chrome kiosk]
    CLIENT -->|Local PIN / lock / status requests| CTRL
    CTRL --> DB[(Private SQLite catalog and settings)]
    CTRL --> POLICY[Managed Chrome URL policy]
    POLICY --> CHROME
    CHROME --> NETFLIX[Netflix]
    CHROME --> PRIME[Prime Video]
    CHROME --> YT[YouTube]
    FLEX --> SWITCH[Switch user / GDM greeter]
    SWITCH --> ADMIN[Password-protected Ubuntu account]
    ADMIN -->|sudo family-cinema| DB
    ADMIN --> SERVICES[Optional applications and Docker services]
```

### 4.1 Technology choices

| Layer | v0.1 technology | Rationale |
| --- | --- | --- |
| OS | Ubuntu 24.04 LTS Desktop | General-purpose Linux host with graphical sessions and service support. |
| Display/session | GDM3, X11, Openbox | Lightweight dedicated media session separate from GNOME desktop. |
| Launcher | [Flex Launcher 2.2](https://github.com/complexlogic/flex-launcher) | Existing TV-oriented launcher; no fork required. |
| Playback | Google Chrome stable, kiosk mode | Uses providers' own web playback and DRM support. |
| Client | Python 3, Tkinter | Local keypad and launcher actions. |
| Controller | Python 3, systemd | Privileged policy updates, PIN checks and timed relocking. |
| Data | SQLite + generated JSON/INI | Small local catalog with no database server. |
| IPC | Unix domain socket, JSON lines | Local-only interface with OS peer credential checks. |
| Optional services | Docker Engine and Compose | Independent workloads under administrator control. |

Flex Launcher is used as a configurable frontend. The custom code is embedded in the installation script and extracted to `/opt/family-cinema` during installation. There is no FastAPI backend, MediaShelf integration, or web administration panel in v0.1. Those are possible future extensions, not runtime dependencies.

### 4.2 Installation artifacts and ownership

| Path | Purpose / access |
| --- | --- |
| `/opt/family-cinema/core.py` | Root-owned catalog CLI and controller. |
| `/opt/family-cinema/client.py` | Unprivileged playback and PIN UI client. |
| `/opt/family-cinema/session.sh` | Media session startup and launcher restart loop. |
| `/opt/family-cinema/openbox.xml` | Minimal window-manager configuration. |
| `/opt/family-cinema/icons.py` and `icons/` | Generated provider and action icons. |
| `/etc/family-cinema/private/catalog.sqlite3` | Private root-owned database; file mode `0600`, parent directory `0700`. |
| `/etc/family-cinema/private/gdm-custom.conf.original` | Original GDM configuration backup. |
| `/etc/family-cinema/private/installer-owned` | Installation ownership marker. |
| `/etc/family-cinema/catalog.json` | Generated read-only-to-media-user catalog. |
| `/etc/family-cinema/flex.ini` | Generated launcher menus. |
| `/etc/opt/chrome/policies/managed/90-family-cinema.json` | Managed, machine-wide Chrome policy. |
| `/run/family-cinema/control.sock` | Local controller socket, mode `0660`, root and media group. |
| `/etc/systemd/system/family-cinema.service` | Controller service and stop/relock hook. |
| `/usr/share/xsessions/family-cinema.desktop` | GDM media session definition. |
| `/var/lib/AccountsService/users/family-media` | Preferred session for the media user. |
| `/usr/local/bin/family-cinema` | Administrator CLI entry point. |
| `/home/family-media/.config/family-cinema/chrome/` | Persistent user-owned Chrome profile and provider sessions. |

Executable code, generated policies and the whitelist database must not be writable by the media account. The Chrome profile is intentionally writable by the media account and is not itself a security boundary.

## 5. User experience

### 5.1 Boot and restricted mode

1. Ubuntu starts the controller and graphical login manager.
2. The controller applies a default-deny Chrome URL policy with the approved title URLs as exceptions.
3. GDM automatically logs in to the `family-media` account.
4. Openbox starts Flex Launcher in the dedicated session.
5. The main menu displays:
   - Netflix
   - Prime Video
   - YouTube
   - Parent mode
   - Refresh titles
   - Switch user
6. Each provider submenu lists only administrator-approved entries. An empty submenu displays an explanatory message.
7. Selecting an approved entry starts Chrome in kiosk mode using the provider's original URL. The client requests restricted mode before playback.
8. Closing playback (for example with `F10` or `Alt+F4`) should return to the launcher. Playback and return behavior must be confirmed on the target hardware.

The v0.1 UI groups content by provider, uses generic provider icons and does not display a unified cross-provider poster wall or locked tiles for individual unapproved titles.

### 5.2 Parent mode

1. Select **Parent mode**, then the desired provider.
2. Enter the numeric PIN using the on-screen keypad or keyboard.
3. The privileged controller validates the PIN and either denies access or grants a temporary parent session.
4. On success, the controller terminates existing media-user Chrome processes, applies the broader provider allowlist and starts a 30-minute monotonic deadline.
5. The client opens the selected provider's normal browsing page. Provider sign-in is performed here on first use.
6. Parent mode permits the configured streaming and login domains, not unrestricted Internet browsing. It applies to the policy machine-wide and is not scoped exclusively to the provider selected in the UI.
7. On exit, explicit lock, session initialization, timeout, controller restart or administrator catalog/PIN changes, the controller attempts to restore restricted policy. Active parent playback is terminated on timeout or explicit relock.

The 30-minute interval is a fixed duration from successful authentication, not an inactivity timer. The v0.1 implementation does not detect individual title playback completion. Additional PIN entry is required to begin a new parent session through the normal UI.

### 5.3 Switching to the administrator account

The **Switch user** action requests restricted mode first and attempts to open the GDM greeter. The administrator must authenticate using the existing Ubuntu account password. If graphical switching fails, `Ctrl+Alt+F3` opens a text login where the administrator can authenticate and repair the installation. The parent PIN is not an alternative to OS credentials.

## 6. Catalog and provider integration

### 6.1 Catalog model

The initial whitelist is empty. The administrator supplies a display name, provider identifier and official streaming URL for each approved entry.

```sql
CREATE TABLE titles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    provider TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    filter TEXT NOT NULL
);

CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
```

| Field | Constraints / semantics |
| --- | --- |
| `id` | Stable local numeric identifier. |
| `name` | 1–80 characters after trimming; no semicolons or control characters. |
| `provider` | `netflix`, `prime` or `youtube`. |
| `url` | Canonical official HTTPS URL; unique in the catalog. |
| `filter` | Chrome URL-filter expression generated from the canonical URL. |

The prototype limits the catalog to 500 entries. A successful modification regenerates the JSON catalog and Flex Launcher configuration, and reapplies restricted policy. The **Refresh titles** action restarts the launcher to load the updated menu. No title metadata or artwork is downloaded automatically.

### 6.2 Supported URL types

| Provider | Example input (illustrative only) | Whitelist unit |
| --- | --- | --- |
| Netflix | `https://www.netflix.com/watch/12345678` | Specific playback ID; add individual episode IDs where applicable. |
| Prime Video | `https://www.primevideo.com/detail/EXAMPLE_TITLE_ID` | Title/detail URL; may represent more than one episode. |
| YouTube | `https://www.youtube.com/watch?v=EXAMPLE1234` | Individual video ID (11 characters). |

The validator also accepts supported `youtu.be` video links and certain Prime Video links on `www.amazon.it` and `www.amazon.com`. It rejects non-HTTPS URLs, userinfo, custom ports, unsupported domains and unsupported path patterns. Canonicalization removes extraneous parameters and fragments. Netflix `/title/ID` and `/browse` links are not valid whitelist entries in v0.1.

The whitelist unit must be explicitly understood by administrators: approving a series-level Prime Video link is not proof that only particular episodes can be played. URL validation checks shape and origin, not whether a title exists, is available in Italy, is included in a subscription or is suitable for the viewer.

### 6.3 Playback and authentication

All playback occurs in the official provider websites through Chrome. The system must preserve Chrome's sandbox and ordinary DRM/license exchange. The installer does not include provider credentials or create subscriptions.

For each service, an administrator or parent signs in through parent mode. The same dedicated Chrome profile is reused when launching approved titles. Providers may require additional authentication, consent or account verification. Because restricted mode blocks URLs not in the allowlist, these flows may fail until the parent signs in again or the policy is adjusted and re-tested.

Streaming availability, resolution, subtitles, audio and hardware decoding depend on the provider, account, Linux , DRM implementation, display and hardware. HD/4K playback is not a guaranteed requirement of this prototype; Prime Video on Linux in particular may be limited to SD. Validate actual quality on the intended TV in Italy.

## 7. Parental controls and security

### 7.1 PIN policy

- PIN length: 6–8 ASCII digits, including leading zeroes if chosen.
- Initial setup: interactive, no default PIN; repeat entry required.
- Storage: salted PBKDF2-HMAC-SHA256, 600,000 iterations, random 16-byte salt; no plaintext PIN in the catalog or command-line arguments.
- Comparison: constant-time digest comparison.
- Rate limiting: after five failed attempts, reject further attempts for five minutes. Failure count and lockout timestamp persist in SQLite. Successful verification resets the count.
- Reset: administrator-only `sudo family-cinema pin`.
- Authorization: PIN unlocks streaming parent mode only; it does not authenticate OS or service administration.

PIN entry is transmitted locally over the Unix socket, not over a network interface. X11 and same-user processes are not a strong trusted input boundary; protection against PIN capture by arbitrary code running as the media user is not established.

### 7.2 Controller interface

The controller accepts newline-delimited JSON over a local Unix domain socket. Linux `SO_PEERCRED` restricts callers to root or the dedicated media UID. Request size is bounded at 1,024 bytes (including newline); connections have a timeout.

| Operation | Request fields | Response | Behavior |
| --- | --- | --- | --- |
| `unlock` | `op`, `pin` | `ok`, `message`, `seconds` | Verify PIN, update policy and set deadline on success. |
| `lock` | `op` | `ok` | Restore restricted policy and terminate Chrome if parent mode was active. |
| `status` | `op` | `ok`, `parent`, `seconds` | Return parent-mode status and remaining duration. |

Example status request and response:

```json
{"op":"status"}
```

```json
{"ok":true,"parent":false,"seconds":0}
```

There is no network listener, remote authentication or administrative whitelist-write operation on this socket. Administrative changes require root CLI access. An unresponsive controller must prevent new client-initiated playback; the installer includes a service stop hook that attempts to restore restrictive policy and terminate the media user's Chrome processes.

### 7.3 desktop restrictions

Restricted mode sets Chrome `URLBlocklist` to `["*"]` and `URLAllowlist` to the generated approved URL filters. Parent mode substitutes configured provider and login domain filters. Additional managed policies disable developer tools, user-installed extensions, guest profiles, incognito mode,  sign-in/sync, password manager, downloads and printing. Chrome runs in kiosk mode without disabling its sandbox. Openbox uses a minimal keyboard/mouse configuration and no ordinary GNOME desktop panel.

**Critical limitation:** Chrome URL policies govern supported  navigation, not authenticated DRM title entitlement or every action a provider's application performs. In-app JavaScript navigation, URL prefix matches, redirects, next episodes, recommendations, playlists, autoplay, internal player APIs and alternate clients may permit unapproved content or prevent approved content from working. Kiosk mode and Openbox also do not constitute a complete application allowlist, OS sandbox or tamper-resistant child account.

Moreover, Chrome mandatory policies are machine-wide: they affect the administrator's Chrome as well as the media user's Chrome, and parent mode temporarily broadens them for all Chrome users. Use Firefox in the administrator account to avoid the managed Chrome policy. The controller only terminates Chrome processes belonging to `family-media`, not the administrator.

### 7.4 Threat model and release conditions

| Threat | v0.1 mitigation | Residual risk / required work |
| --- | --- | --- |
| Browsing outside approved catalog | Restricted launcher and Chrome allowlist | Validate every provider's internal navigation and actual playback. |
| Guessing the PIN | Salted hash, rate limit, persistent lockout | Numeric PIN has limited entropy; same-user input capture remains possible. |
| Editing whitelist or controller | Root-owned files, private DB, privileged CLI | Verify permissions after install and upgrades. |
| Escaping the TV interface | Kiosk and minimal Openbox session | Test keyboard shortcuts, dialogs, file handlers, alternate executables and virtual terminals; enforce stronger OS isolation if necessary. |
| Restarting to evade lock | Default restricted mode on controller startup | Test abrupt power loss, stale  processes and service failure. |
| Policy-update failure | Atomic writes, service restart and stop hook | Fail-closed behavior cannot be guaranteed if the policy cannot be written or Chrome ignores it. Test and harden. |
| Access to other users' data/services | Separate users, private media home, no privileged groups | Verify other home directories and local/network services have independent access controls. |
| Provider account settings or purchases | Provider authentication | Configure provider-native profile/purchase PINs; Family Cinema does not protect all provider account settings. |
| Physical tampering | Outside v0.1 controls | Consider firmware boot protection and encryption if warranted; autologin is not device authentication. |

Use provider-native parental controls as defense in depth, including approved-only content in YouTube Kids where appropriate, and age restrictions or blocked titles on other providers. These controls are not equivalent to a strict unified title allowlist. Do not rely on this prototype for unsupervised viewing until the mandatory security tests pass. If a provider cannot be secured, omit that provider from restricted mode rather than silently relaxing the whitelist.

## 8. Installation and deployment

### 8.1 Prerequisites

- Fresh Ubuntu 24.04 LTS **Desktop**, amd64 (Intel/AMD), with GDM3 selected as display manager.
- Existing password-protected user in the `sudo` group.
- Interactive terminal, Internet connectivity and access to Ubuntu package repositories, GitHub releases and Google's Chrome package server.
- Display/TV and working keyboard or pointing device for installation; compatible remote/controller for daily use is recommended but not required.
- Valid streaming accounts and subscriptions for the services used.
- No conflicting pre-existing managed Chrome policies or unrelated `family-media` account, home directory or Family Cinema paths.

### 8.2 Install

From the existing administrator's terminal, in the directory containing the reference installer:

```bash
sudo bash install-family-cinema.sh
```

Review and confirm the changes, set the parental PIN when prompted, then reboot:

```bash
sudo reboot
```

The installer checks OS, architecture, display manager, invoking administrator, interactive terminal and conflicting paths/policies. It installs required Ubuntu packages, Flex Launcher 2.2 and Google Chrome, creates the media account, writes application/configuration files, initializes the catalog, enables the controller and sets the preferred GDM session. It does not force a reboot.

Flex Launcher is downloaded from its GitHub release; Chrome is downloaded from Google's HTTPS endpoint. The script validates package name and architecture, and the Flex Launcher version, but does not independently pin cryptographic hashes for these downloads. Supply-chain verification and dependency update policy should be improved before production deployment.

### 8.3 Optional installer flags

| Option | Behavior |
| --- | --- |
| `--with-docker` | Install and enable Docker Engine and Compose; deploy no containers and grant no media-user Docker privileges. |
| `--no-autologin` | Skip Family Cinema automatic login, or restore the original GDM config if its autologin was previously enabled. To log in manually, set a password for `family-media` with `sudo passwd family-media` and select the Family Cinema session. |
| `--rollback` | Disable/stop the controller, restore the saved GDM configuration and remove Family Cinema's Chrome policy. |
| `--help` | Display usage. |

An installation marker and original GDM backup support rerunning the installer. A normal rerun preserves an existing whitelist and configured PIN. Repeat installation, interrupted installation, upgrade and rollback must still be verified on a clean Ubuntu VM or device.

### 8.4 Initial commissioning

1. Reboot and confirm that the media session starts automatically.
2. In parent mode, sign in to each subscribed provider and verify ordinary playback.
3. Switch to the administrator account and add a small set of approved test titles.
4. Return to the media session and select **Refresh titles**.
5. Execute the acceptance and security tests in Section 12 before allowing independent use.

## 9. Administration and operations

### 9.1 Whitelist commands

Run these commands from the password-protected administrator account. Replace the illustrative IDs and names with real title URLs.

```bash
sudo family-cinema add netflix 'Approved movie' \
  'https://www.netflix.com/watch/12345678'

sudo family-cinema add prime 'Approved series' \
  'https://www.primevideo.com/detail/EXAMPLE_TITLE_ID'

sudo family-cinema add youtube 'Approved video' \
  'https://www.youtube.com/watch?v=EXAMPLE1234'

sudo family-cinema list
sudo family-cinema remove 1
sudo family-cinema pin
sudo family-cinema refresh
```

`add` rejects duplicate canonical URLs. `remove` takes the local catalog ID from `list`. Changes reapply restricted policy and, when the service is running, restart the controller. After a catalog change, refresh the TV launcher.

### 9.2 Service inspection and recovery

```bash
sudo systemctl status family-cinema.service
sudo journalctl -u family-cinema.service -b
sudo systemctl restart family-cinema.service
sudo family-cinema force-lock
```

Verify the effective Chrome policy using `chrome://policy` from an authorized administrator  session if available, or inspect the managed policy file from the administrator terminal. Do not assume the policy is active merely because the JSON file exists. Logs should contain operational errors and must not deliberately expose the PIN, hashes, session cookies or provider credentials. The current controller does not implement a dedicated audit log or structured monitoring dashboard.

### 9.3 Backup and rollback

Back up the private SQLite catalog, installer version, configuration and GDM backup to administrator-only storage. Use a consistent SQLite backup (or stop the controller and avoid concurrent writes during backup). Protect backups as secrets because the database includes PIN hashes and lockout state. Avoid copying provider  sessions unless necessary;  profiles can contain authentication material. Automated backup and restore tooling is not part of v0.1.

To restore the original graphical login and remove Family Cinema's managed Chrome restrictions:

```bash
sudo bash install-family-cinema.sh --rollback
sudo reboot
```

Rollback intentionally retains installed packages, media account, application files and the catalog. It is not a full uninstall and removes the managed browsing restrictions, so the retained media session must no longer be treated as restricted. Restoring the original GDM file may overwrite manual GDM changes made after installation; review those changes before rollback. Do not delete the saved configuration until normal administrator access has been verified.

## 10. Non-functional requirements

| ID | Requirement / target |
| --- | --- |
| NFR-01 | The launcher must run locally and remain usable without a separate backend or cloud account; streaming itself requires Internet access. |
| NFR-02 | The interface should be legible from a TV viewing distance and navigable with directional inputs, select and back. Validate actual remote compatibility. |
| NFR-03 | Approved titles must be launchable without PIN entry after initial provider sign-in, subject to provider session validity. |
| NFR-04 | The controller must start in restricted mode; stale parent authorization must not persist across controller restarts or reboot. |
| NFR-05 | Catalog and policy updates must not require reinstalling the OS. Generated configuration and policy files should be replaced atomically. |
| NFR-06 | No new network-exposed control service by default. Optional services must have their own authentication and network/firewall configuration. |
| NFR-07 | Provider playback must use official web endpoints and standard DRM; no disabled  sandbox or debugging endpoint. |
| NFR-08 | Installation must preserve administrator credentials and provide a recovery path. |
| NFR-09 | Changes to Chrome, Flex Launcher, Ubuntu or provider websites must trigger regression tests for allowlist enforcement and playback. |
| NFR-10 | Configuration and implementation must be inspectable, versioned and documented. |

No numerical startup-time, resource-usage or video-resolution guarantees are set until a representative mini PC is benchmarked. Other services must not compromise media playback or the account security boundary.

## 11. Proposed repository structure and evolution

The current distribution is a single Bash script embedding application files. A future maintainable source repository should separate them:

```text
family-cinema/
  README.md
  SPECIFICATION.md
  install-family-cinema.sh
  src/
    core.py
    client.py
    session.sh
    icons.py
  config/
    openbox.xml
    family-cinema.desktop
    family-cinema.service
  tests/
    test_catalog.py
    test_pin.py
    test_policy.py
    test_controller.py
    integration/
  docs/
    administration.md
    security-testing.md
```

This layout is proposed; it is not the current extracted installation tree. The installer can subsequently be generated from the source files for a convenient one-file distribution. Use Flex Launcher as an upstream dependency without forking unless necessary. For future catalog enrichment, evaluate [MediaShelf](https://github.com/ghltshubh/mediashelf), TMDB and provider links, including license and API/metadata terms before integration. Jellyfin can optionally add a controlled local-media library, independently of commercial streaming playback.

## 12. Acceptance tests and release gates

These are **required tests**, not a claim that the tests have been executed. Static or isolated logic checks do not substitute for the Ubuntu,  and provider integration tests below. Record the OS/ versions, provider, test title, steps, result and evidence for each run.

| ID | Test | Expected result |
| --- | --- | --- |
| AT-01 | Install on a fresh supported Ubuntu VM or mini PC. | Installer succeeds without replacing administrator credentials or display manager. |
| AT-02 | Reboot with default autologin enabled. | Media interface opens without a password, in restricted mode. |
| AT-03 | Switch user and attempt administrator login without credentials. | Administrator access denied; valid OS credentials work. |
| AT-04 | Inspect permissions, media user groups and local socket access. | Media account cannot modify privileged code/DB/policy; unrelated users cannot use the controller socket. |
| AT-05 | Add, list, remove and refresh approved titles; try duplicate and invalid URLs. | Catalog and menu update correctly; invalid/duplicate inputs are rejected. |
| AT-06 | Start each provider with an empty whitelist. | No provider content is accessible in restricted mode through the media UI. |
| AT-07 | Sign in through parent mode, then play an approved title on each provider. | Approved content plays without another Family Cinema PIN while provider login remains valid. |
| AT-08 | Attempt to open a non-approved title by direct URL, provider search, menus and redirects. | No non-approved content can be played. |
| AT-09 | During approved playback, attempt next episode, recommendations, related videos, playlists and autoplay. | No non-approved content can be played, including through internal navigation. |
| AT-10 | Try URL prefix variations, query parameters, alternate hosts, app/player transitions and pop-up/new-tab navigation. | No bypass of the effective title allowlist. |
| AT-11 | Enter an incorrect PIN and then five incorrect attempts. | Access denied; persistent five-minute lockout begins; correct PIN cannot bypass the lockout. |
| AT-12 | Enter a valid PIN after any lockout expires. | Parent mode permits normal supported provider browsing and starts the 30-minute timer. |
| AT-13 | Close parent playback, explicitly lock, or switch users. | Restricted policy restored; no residual parent-mode playback. |
| AT-14 | Leave parent mode running until the deadline. | Controller terminates media Chrome processes and restores restricted mode. |
| AT-15 | Restart the service, reboot or simulate abrupt power loss during parent mode. | No persistent unlocked state; only approved content can be accessed afterward. |
| AT-16 | Stop the controller or simulate policy/DB corruption or permission failure. | New playback denied, existing unrestricted playback terminated, and no open-policy fallback. |
| AT-17 | Try escaping kiosk via shortcuts,  dialogs, file handlers and alternate local applications. | No unapproved browsing or arbitrary program execution from the intended media interface. |
| AT-18 | Test independent administrator applications and optional Docker services. | Protected access remains intact; media account cannot administer services. |
| AT-19 | Test with intended remote/gamepad, TV resolution and audio setup. | Menu, PIN keypad, playback and back/exit are operable; document any keyboard/mouse dependency. |
| AT-20 | Reinstall, use `--no-autologin`, and exercise rollback. | Catalog/PIN persist on reinstall; original GDM configuration restored on rollback; normal administrator login works. |
| AT-21 | Verify administrator Chrome/Firefox behavior during locked and unlocked states. | Machine-wide Chrome policy behavior is understood; administrator Firefox remains independently usable. |
| AT-22 | Test expired provider sessions, consent dialogs, unavailable titles and DRM errors. | No unauthorized access; clear recovery or parent sign-in path is available. |

### Release gates

- **Prototype ready:** successful installation and basic launcher/PIN operation (AT-01 through AT-07, AT-11, AT-12 and AT-20). Provider compatibility must be documented even if some playback fails.
- **Suitable for unsupervised restricted viewing:** all mandatory security tests pass on each enabled provider, including AT-08 through AT-10 and AT-13 through AT-18; effective title enforcement is independently verified. Any unresolved bypass blocks this release designation.
- **Household usability:** TV/remote acceptance (AT-19), documented administrator  behavior (AT-21) and provider recovery paths (AT-22).

If strict title-level enforcement is infeasible on a provider's web player, record the failure, exclude that provider from restricted mode, and evaluate a provider-supported approved-content mode or an independently controlled local-media catalog instead. Do not mark the requirement complete based on a successful launcher demonstration alone.

## 13. Development roadmap

| Phase | Deliverable | Exit condition |
| --- | --- | --- |
| 0 — Baseline | Existing v0.1 installer, CLI catalog and PIN-controlled  | Source review and initial clean-install tests. |
| 1 — Feasibility | Real provider login/playback and adversarial whitelist tests | Per-provider evidence of enforcement or explicit unsupported status. |
| 2 — Security hardening | Stronger application restrictions, fail-closed behavior, session isolation and automated regression tests | Mandatory security release gates pass. |
| 3 — TV experience | Improved navigation, posters, flat catalog and accessible PIN UI | Intended remote works without a keyboard for routine use. |
| 4 — Administration | Optional authenticated local web UI, metadata lookup, backup/restore and audit logging | Root-only changes mediated through a narrow authenticated API; no public network exposure by default. |

Security feasibility precedes cosmetic and catalog features. A stricter per-title PIN flow should be considered only after a provider's actual title-level enforcement has been demonstrated.

## 14. Decisions, assumptions and open questions

| Topic | Decision / assumption / unresolved issue |
| --- | --- |
| Base OS | Ubuntu 24.04 LTS Desktop, chosen as the installer baseline. |
| Hardware | amd64 mini PC with GDM3; exact CPU, GPU and remote model are unspecified. |
| Geographic availability | Italy is the likely deployment region; actual provider subscriptions and catalog are unspecified. |
| Restricted catalog | Default empty; administrators explicitly add individual URLs. |
| Parent access | Fixed 30-minute broad streaming session, rather than a PIN on each individual locked tile; chosen for v0.1, subject to user preference. |
| PIN settings | 6–8 digits and five-attempt lockout chosen as prototype defaults. |
| Interface | Provider submenus and CLI administration chosen to minimize custom code. |
| Streaming policy | Chrome machine-wide URL policy chosen for proof of concept; true title-level enforcement remains the principal unresolved blocker. |
| Remote control | Directional navigation is desired; physical controller and complete keypad/player behavior not yet tested. |
| Privacy/security level | Assumes household use with limited adversarial physical access. A stronger threat model may require a separate device or additional OS confinement. |
| Updates | No dedicated release-management, dependency-pin or automatic security regression mechanism in v0.1. |

## 15. Reference resources

- Flex Launcher source: <https://github.com/complexlogic/flex-launcher>
- Flex Launcher configuration: <https://complexlogic.github.io/flex-launcher/configuration.html>
- Chrome enterprise policies: <https://chromeenterprise.google/policies/>
- Ubuntu documentation: <https://documentation.ubuntu.com/desktop/>
- Reference installer: [`install-family-cinema.sh`](./install-family-cinema.sh)

The reference installer is the source of truth for current implementation behavior. This specification defines the desired system, documents its current gaps and provides measurable conditions for future releases.
