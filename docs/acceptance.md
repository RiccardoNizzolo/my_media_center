# Ubuntu and TV acceptance record

Status: **not executed on target hardware**. Unit tests cannot establish the
following results. Record date, Ubuntu/kernel, Chrome/Flex/Remapad versions, CPU/GPU,
TV resolution, remote/controller model, provider/account region, title ID and evidence.
Keep PINs, passwords, cookies and account tokens out of logs/screenshots.

## Installation and recovery

- On fresh Ubuntu 24.04 Desktop amd64 with GDM3, run `--check`, then install.
  Confirm the existing administrator password and desktop still work.
- Reboot: dedicated media session opens; controller starts locked; no title
  launches in default mode; no password is needed for the media session.
- Confirm `family-media` has no sudo/docker/lxd/disk/libvirt/input privileges;
  root owns application/controller/policy/catalog files; private data is inaccessible.
- Inspect `chrome://policy` in PIN-controlled G10S remote help. Check that policies
  load without errors and both Family Cinema Remote and Remapad are installed.
  Check the adapter ID against `/etc/family-cinema/navigation.json`; its help page
  must load and a provider page must show the cyan selection after pressing an arrow.
  Reinstall a changed adapter source and confirm its version updates with the same
  extension ID. Confirm the administrator Chrome
  effect and independent Firefox use.
- Verify Main account and F9 reach GDM from both the launcher and Netflix; if unsupported, test Ctrl+Alt+F3 recovery.
- Reinstall: keep PIN, catalog and provider profile. Exercise `--no-autologin`,
  manual media login, and restoring autologin.
- In a disposable VM, interrupt an install after account/package/configuration
  stages. Retry and rollback. Ensure original login configuration is recoverable.
- Edit a managed integration file as administrator; ensure installer/rollback
  refuse to silently overwrite it. Reconcile the edit and retry.
- Roll back from the administrator account: no media autologin, no active media
  session, no Family Cinema Chrome policy; original configuration restored exactly.
  Data/packages remain. Reinstall after rollback.

## Provider and remote navigation — repeat for each provider

- Sign in through Parent mode. Handle consent, 2FA and profile selection. Reopen
  provider and confirm persistent login; also test expired sessions and unavailable titles.
- With the intended controller, browse rows/cards, search with an on-screen keyboard,
  select episodes, play/pause, seek, choose subtitles/audio and return to the launcher.
- Explicitly record whether the input is a gamepad, keyboard-like remote or CEC.
  Do not count launcher-only navigation as success inside Netflix/Prime.
- Intended device: **G10S 2.4GHz USB air mouse**. Test with gyro off for arrows/OK,
  then gyro on for pointer fallback. Record actual Back/Home key codes; Back may
  emit Escape, BrowserBack or Backspace. The target Home button emits XF86Back;
  confirm it stops playback and relocks like F10. Openbox reserves XF86Back globally,
  so use the target remote's Del button (Backspace, 0xff08) for browser navigation.
  Confirm Del closes recognized dialogs or goes back while browsing, and deletes
  text in input fields and the on-screen search keyboard.
  Confirm all rows and carousel arrows can
  be reached; test searching with only arrows/OK, including Delete and Search.
  Password/CAPTCHA entry, subtitles/audio, volume and the microphone may need
  pointer/keyboard or additional device-specific mapping. Voice is not configured.
- Confirm PIN entry and cancellation using arrows/D-pad and select/back. Test
  controller reconnect and verify there is no duplicate navigation.
- Check readable TV sizing, HDMI audio, fullscreen behavior, actual playback
  resolution and dropped frames. Prime may be limited to SD on Linux.
- Close the last browser tab, use F10/Home, and switch users during playback.
  The browser stops and parent access does not persist.
- Leave parent playback running for 30 minutes. Confirm it stops on time despite
  activity. Re-entering parent mode must require the PIN again.
- Stop/kill the client and controller separately during parent playback. Check
  heartbeat expiry/ExecStopPost, browser termination and deny-all policy restoration.
  Repeat with a missing/corrupt catalog and unwritable policy in a disposable VM.

## Approved-title enforcement — supervised experiments only

Add one real title and confirm it opens without a PIN, including after upgrading an
installation with experimental playback disabled. Then test direct launch and every alternate path in specification AT-08–AT-10:
search, profile changes, next episode, recommendations, autoplay, playlists, redirects,
new tabs, URL variations and in-page player transitions. Confirm the actual video ID
that plays rather than relying on the displayed address or hidden tiles.

If any unapproved content is accessible, stop the session and remove affected entries from the approved catalogue. A passing launch demonstration never establishes FR-05. Repeat after any
provider, browser, extension or launcher update. OS escape/confinement tests from
AT-17 remain required before unsupervised restricted use.

Result template:

| Date / versions | Test | Provider / title / input | Pass / fail / blocked | Evidence / follow-up |
| --- | --- | --- | --- | --- |
| | | | | |

## Upgrade controls and starter catalog

- Upgrade an existing installation; verify the six starter links are imported once,
  existing titles and PIN persist, and deleted starter entries stay deleted on reinstall.
- Test F9 from Netflix, select the normal Ubuntu account, and authenticate with its password.
- Test F12 and the Restart tile with keyboard and G10S arrows/OK: initial selection
  is Cancel, Escape cancels, and explicit Restart reboots. Save other accounts' work first.
- Confirm restart works with another logged-in account and respects application inhibitors.
- Confirm rollback removes the Family Cinema restart polkit rule.
- Verify the local Netflix episode and Bluey video pickers on the real providers.
  Do not equate opening a page with enforcement of all linked content.

## Readable catalogue upgrade

- Reinstall over the old starter catalogue and verify Netflix numeric labels become
  the verified names in README. Preserve custom labels and deleted entries.
- Open the unified home list, check wrapping long titles and D-pad scrolling, then select
  a title. No Parent PIN prompt should appear. Parent mode must still require PIN.

## Netflix series playback

- With Netflix already signed in, select Daniel Tiger, then episode 1. Confirm
  the local episode picker appears and Netflix opens `/watch/70276828` without PIN.
- Repeat with Pimpa episode 1 (`/watch/81104310`). Each list explicitly covers only
  the first 10 episodes currently verified from the public Netflix metadata.
- Check the next episode within the same list. Unlisted episodes and unrelated
  series must not be added to the Chrome allowlist.
- Check La mamma ghepardo still opens `/watch/81457245`, and Pallino and Secrets of
  Squirrels now open `/watch/81276049` and `/watch/81577604` respectively.
- Cancel the local episode picker: no browser or parent session should start.
- These are target-device checks; the Python tests verify routing and policy
  generation, not authenticated Netflix playback or DRM.

## Parent whitelist controls

- Install/upgrade, verify native-host registration, then open Parent mode → Configuration.
- Enter the PIN; add, rename and remove an entry. Check persistence after reboot.
- In a provider title/series detail tab press F7, review the prefilled name and URL,
  and save. Back to browsing must restore the provider; F10 must relock.
- Confirm duplicate, unsupported, empty and over-limit entries show clear errors.
- Verify F7 and catalog edits fail in restricted playback and after lease expiry.
- Verify the original parent deadline is unchanged by editing.
- Verify newly added known Netflix series retain only their verified episode lists.
- Roll back and confirm the native-host manifest is removed/restored.


## Unified home and Bluey videos

- Log in to Family Cinema: titles from all providers should be visible in the same
  scrolling list without choosing Netflix, Prime or YouTube first.
- Select Bluey, then one of its 10 verified videos. Confirm Chrome opens a direct
  watch URL without PIN. Complete YouTube consent if requested, then check playback.
- Cancel the video picker: return to the unified home. Exit playback with F10:
  return to the unified home. Verify Parent mode, account switching and restart.
- Add/remove a title in the parent configuration, return home and verify the list
  reloads. Confirm an empty catalogue still exposes the system controls.


## Two-column home and YouTube fullscreen

- Verify the home screen gives roughly two-thirds of its width to the title list
  on the left and one-third to the controls on the right at 720p, 1080p and 4K.
- Up/Down should stay within the current list. Left/Right should switch lists and
  restore the last selection there. Scrolling titles must not move the controls.
- An empty catalogue must still allow Parent mode, account switching and restart.
- Open a Bluey video. Without clicking, the player should fill the kiosk screen
  without cropping the video. Check play/pause, seeking, captions and volume.
- Escape or F returns to the page; F expands it again. The fullscreen button can
  exit the expanded view. A new video defaults to expanded view again.
- Confirm consent, search and other providers keep their normal layout, typing F
  in text inputs works, and F10 still returns home.
