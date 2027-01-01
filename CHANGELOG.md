# Changelog

## 2027.1.3 (2027-01-01)

- Media player tiles now show the current station or album artwork as a tinted background and a square thumbnail. If the player has no artwork, its icon stays visible.
- Tap a media player tile or dashboard chip to see track details and control that player. The popup shows the playback, volume, mute, power and source controls supported by the selected zone. Existing tiles update automatically.

## 2027.1.2 (2027-01-01)

- Adjust **Broadcast volume** and **Call volume** separately for each receiving screen from Home Assistant device controls or screen popups. Levels range from 0% to 400% and default to 100%. Call changes apply live. Broadcast changes apply to the next message and use FFmpeg for audio processing.
- Choose who can start calls and send broadcasts under **General settings**. Allow Home Assistant users to contact the screen, allow the screen to contact users, or enable both directions. Existing selected users keep both directions by default. Answered calls retain two-way audio.

## 2027.1.1 (2027-01-01)

- Added **Arcane Intercom** for two-way calls and voice broadcasts between screens and signed-in Home Assistant users. Access is disabled until you select **Home Assistant intercom users** in each screen's **General settings**.
- Use the sidebar, the optional `custom:arcane-intercom` dashboard card, or both. The integration registers the frontend automatically. Turn off sidebar access for card-only use.
- Incoming calls appear across Home Assistant views while the sidebar receiver is enabled. Keep Home Assistant open on local HTTPS. Locked-phone notifications are not supported.

## 2026.12.17 (2026-12-31)

- Added **Lightweight mode** under **General Settings** for each built-in Arcane dashboard. It starts off by default. Turn it on to simplify glass panels, reduce motion, skip duplicate updates and release camera tiles when closed. Camera refresh rates and call controls stay the same.

## 2026.12.16 (2026-12-31)

- Added **Refresh PiPup info** under Controls. Version and permission checks now run at startup and on demand. The memory sensor and automatic trim share a single reading every 30 minutes.
- Added a **PiPup Service notifications** switch under Controls and enable/disable actions for ADB-managed Hikvision DS-KH9XXX screens running Android 10 build 44740. The switch reads the channel at setup and verifies requested changes without periodic polling. Existing settings are preserved on upgrade.

## 2026.12.15 (2026-12-29)

- Hide the weather detail page's **Next hours** card when the selected weather provider returns no hourly forecast.

## 2026.12.14 (2026-12-29)

- Reorganized the options menu with clearer Main screen, Pages, button, sensor, layout, reorder, general settings, and backup sections. Main screen chips now appear alongside main buttons in the same name/icon customization picker. Grouped script occurrence, variable editing, and removal actions under **Scripts**.
- Added a weather shortcut when a weather entity is configured. It opens a full-screen view with current conditions, hourly details, and a daily forecast.

## 2026.12.13 (2026-12-29)

- Fixed the PiPup setup flow's error handling when its async installation check completes after the progress form is reopened.

## 2026.12.12 (2026-12-29)

- Added a setup option for PiPup that is already installed. It validates PiPup's version and overlay permission over HTTP and skips ADB-based installation and maintenance.
- Scaled the Arcane Screen page to the PiPup WebView viewport so configured width and height also resize the page content.

## 2026.12.11 (2026-12-29)

- Page row headings are optional and can be saved blank.

## 2026.12.10 (2026-12-29)

- Vacuum entities on the screen now open vacuum controls instead of trying to toggle the entity. The popup provides the actions and fan-speed selector supported by that vacuum.

## 2026.12.9 (2026-12-29)

- Updated the bundled, checksum-verified PiPup APK from `1.4.0-beta.1` to stable upstream `1.4.0`. It has the same tested launcher and sound-only APIs.

## 2026.12.8 (2026-12-28)

- Promoted the tested `2026.12.8b1` update to stable. This release uses the official PiPup `1.4.0-beta.1` APK with saved dashboard launcher support and sound-only call chimes.
- Added a per-screen **Uninstall PiPup** configuration button. Use **Reinstall PiPup APK** to install this release's pinned APK again.

## 2026.12.8b1 (2026-12-28)

- Updated PiPup to the official upstream `1.4.0-beta.1` APK, verified by its published SHA-256. PiPup's new `/launcher` API now saves the dashboard popup that opens when its app icon is tapped; incoming call chimes use the upstream sound-only API.
- Added a per-screen **Uninstall PiPup** configuration button. Use **Reinstall PiPup APK** to install this release's pinned APK again.

## 2026.12.7 (2026-12-27)

- Clearing a customized button, chip, or page entity name now restores the entity's normal name instead of saving the previous custom text again.
- Reordered the options menu and clarified its labels and customization help text.

## 2026.12.6 (2026-12-27)

- Repeated script buttons no longer all glow when their shared Home Assistant script entity is running. Only the button that was pressed gets a brief visual highlight.

## 2026.12.5 (2026-12-27)

- Long page content now scrolls vertically when it exceeds the screen height. The page header stays visible, vertical touch scrolling is enabled, horizontal swipes still navigate between pages, and page activity resets the return-to-main timer.

## 2026.12.4 (2026-12-27)

- Added **Remove script occurrence** to delete one duplicate script copy along with its variables and custom order entry. Regular configured entities and buttons can still be removed with the × in their Main screen or page editor.

## 2026.12.3 (2026-12-26)

- Added a direct **Add script occurrence** option. It lets the same script be placed multiple times as a main button, chip, page button, or page entity, with separate names, icons, and variables for each occurrence.

## 2026.12.2 (2026-12-26)

- Added a **Dashboard** switch for each screen. It shows or dismisses the dashboard, reflects its visible state, and keeps it dismissed when switched off.
- Added buttons to restart PiPup, show or hide the welcome screen, and wake the Android display.

## 2026.12.1 (2026-12-26)

- Added **General settings** for screen mode, dashboard URL, broadcast URL, clock, call state, entrance controls, return timing, dimensions, and PiPup maintenance. Added short descriptions to every options menu and form.
- Added per-screen **Arcane Screen** or **Home Assistant dashboard** display mode. HA dashboards open in PiPup's WebView and use Home Assistant's own sign-in flow.
- Replaced the Main screen's Script data text field with **Edit script variables**, which accepts YAML including Home Assistant's `data:` block. The same script can be added multiple times to main buttons, chips, page buttons, or page entities, each with its own variables and customized display name.
- Added **Arrange item order** to set the position of Main screen buttons/chips and page buttons/entities within their section.
- Split PiPup version and Android microphone, overlay, audio-settings, and notification checks into individually named diagnostic sensors. All diagnostics share one ADB check.
- PiPup installation uses the pinned `1.3.0-arcane6` APK. When switching to an APK with a lower Android versionCode, installation first tries Android's downgrade option, then falls back to uninstall/reinstall and reapplies permissions.

## 2026.12.1b3 (pre-release)

- Reverted PiPup to the exact patched APK from release `2026.12.0` and restored its reported version `1.3.0-arcane6`. The APK is checksum-pinned and has the same versionCode as that release.
- PiPup installation now tries Android's `-d` install option when switching to an older versionCode, then falls back to uninstall/reinstall if Android rejects the downgrade. Permissions are reapplied after installation.

## 2026.12.1b2 (pre-release)

- Re-published the beta with the exact same official PiPup `1.3.0` APK as `2026.12.1b1` (SHA-256: `460d96d4b149ed4193f79f73384ec566603f4d01b77b32bc6836db5cf3b6c05b`).

## 2026.12.1b1 (pre-release)

- Added a per-screen display mode to show either Arcane Screen or a Home Assistant dashboard view in PiPup. Configure a route such as `/lovelace/0`; if Home Assistant asks for authentication, sign in through its own page on the device. Arcane Screen does not collect or store Home Assistant login credentials.
- Updated PiPup diagnostics and automatic installation to expect the official upstream PiPup `1.3.0` release distributed with this beta.
- Documented that dashboard performance depends on its cards and the Android screen's hardware.

## 2026.12.0 (2026-12-25)

Feature release since the Arcane Screen fork from the original 0.1.3.1 release.

- **Flexible pages:** configure up to eight pages per screen, hide pages separately on each screen, split button and entity rows where you choose, and add optional headers between rows. Button rows hold up to seven items; entity rows can use two or four columns. Move between pages with swipes or arrows and exit directly. The main screen keeps its six big buttons and eight chips.
- **Custom controls:** add buttons for any Home Assistant domain, toggle covers, pass script variables through the UI or JSON, and customize names and icons for buttons, chips, entities and sensors. Long-press supported light buttons for brightness, color temperature and color controls.
- **Configuration transfer:** export and import the complete screen configuration, including newer options.
- **Camera dashboard:** view four camera feeds at a time, swipe or page through larger camera lists, and tap a camera to enlarge it.
- **Energy dashboard:** browse energy distribution and electricity history, live electricity rates and battery state of charge/capacity, plus hourly water and gas pages from Home Assistant's Energy configuration.
- **Voice between screens:** record and broadcast a message to selected screens, choose one to five plays, and have the repeat count remembered. Start live calls between screens with an incoming-call screen and ringing until answer or decline.
- **Screen-to-screen navigation:** swipe between configured devices from the main screen; the active screen name appears above the clock, and the original screen returns after 90 seconds.
- **PiPup controls and diagnostics:** inspect the installed APK, permissions and memory; apply permissions or reinstall PiPup from the integration; open Android settings; configure nightly restarts; and automatically trim memory when needed.

PiPup pull requests included in this feature set:

- [#113 Add sound-only playback endpoint](https://github.com/mhoogenbosch/PiPup/pull/113)
- [#115 Return to saved Arcane dashboard from PiPup launcher](https://github.com/mhoogenbosch/PiPup/pull/115)

## 0.1.5.19

- Updated the custom PiPup APK base from v0.31.0 to upstream v1.2.0 while retaining Arcane's restricted HTTPS microphone access.
- Removed the unreliable all-channel notification toggle from screen options and stopped overriding Android's notification setting at startup. Use `arcane_screen.open_pipup_notification_settings` to change the Service channel manually.

## 0.1.5.18

- Added an optional HTTPS Home Assistant origin for voice broadcast; the microphone button stays hidden when it is blank.
- Added a 1–5 broadcast repeat selector that remembers the last choice and waits for each playback to finish before replaying.
- PiPup install/update now grants microphone and audio app permissions, plus Android 13+ notification permission.
- Updated Arcane PiPup to 0.31.3-arcane1 with Android notification permission declared.

## 0.1.5.17

- Fixed Android WebView microphone capture by granting PiPup audio-routing settings permission in addition to microphone permission.
- Updated the custom PiPup app version so the integration installs this microphone fix automatically.

## 0.1.5.16

- Added an Arcane PiPup build that declares microphone permission and grants WebView audio capture only to the configured HTTPS Home Assistant origin.
- The integration installs the Arcane PiPup release APK, grants its microphone permission over ADB, and installs it automatically when the app version changes.
- The release workflow builds and publishes `PiPup.apk` with a SHA-256 checksum from pinned PiPup v0.31.0 source.
- Replacing the official PiPup signing certificate requires one uninstall/reinstall; PiPup app-local data is reset during that migration.

## 0.1.5.15

- Added a Main screen voice broadcast button to record a short message and send it to other configured Arcane Screens.
- Added short-lived, local-only audio delivery through Home Assistant and PiPup playback on the selected screens.

## 0.1.5.14

- Replaced the Android WebView native light color picker with an on-screen color palette.

## 0.1.5.13

- Opened light controls directly when a light button is held, without relying on Android WebView to synthesize a click.

## 0.1.5.12

- Fixed touch handling for light brightness and color-temperature controls on Android WebView screens.

## 0.1.5.11

- Removed default section labels from pages when their optional headers are blank.

## 0.1.5.10

- Fixed a missing import that stopped the screen data feed after adding Main screen chip customization.

## 0.1.5.9

- Added UI customization for Main screen chip names and icons.

## 0.1.5.8

- Changed page entities and sensors to compact name / state rows, with a per-page default of 2 or 4 entities per row.

## 0.1.5.7

- Fixed optional page headers so blank values save as empty instead of restoring the previous text.

## 0.1.5.6

- Fixed clearing saved page buttons and entities headers in the page editor.

## 0.1.5.5

- Expanded the selectable button and page icons with appliance, media, network, home, and sensor symbols.

## 0.1.5.4

- Added UI customization for page entity and sensor tile names and icons.
- Renamed the big-button customization menu item to clarify it covers Main screen and page buttons.

## 0.1.5.3

- Added a main-screen camera page with four live previews per page, swipe or arrow navigation, and tap to enlarge / restore.
- Fixed clearing the optional buttons and entities headers on a page.

## 0.1.5.2
- Added a per-page checkbox to show or hide each page on an individual screen.

## 0.1.5.0

- Long-press a light big button to open brightness, color-temperature, and color controls supported by that light.

## 0.1.4.9

- Added a guided UI to edit script variables while keeping the Script data JSON field available.
- Added a UI row editor for page button/entity row sizes and per-row headings.
- Added a Visit link on each screen device to open its configured dashboard page in a browser.

## 0.1.4.8

- Replaced JSON button name / icon overrides with a guided UI to select and customize each Main screen or page big button.

## 0.1.4.7

- Added per-button name and icon overrides for Main screen and page buttons, with values aligned to selected button order.

## 0.1.4.6

- Refresh Android Settings before opening PiPup's notification page so the global notification toggle reflects the latest ADB state.

## 0.1.4.5

- Added `arcane_screen.open_system_settings` to open the Android Settings home screen on a selected device over ADB.

## 0.1.4.4

- Apply PiPup's global Android notification AppOp and read it back to confirm Android accepted the configured on / off state.

## 0.1.4.3

- Increased ADB command and file-transfer timeouts from 30 to 45 seconds for slower screens during PiPup installation.

## 0.1.4.2

- Moved the PiPup Android notification enable / block control into each screen's options. It applies through ADB when the screen starts or its options are reloaded.
- The option controls all PiPup notification channels; the Android settings service remains available for channel-specific controls.

## 0.1.4.1

- Added `arcane_screen.set_pipup_notifications` to enable or block PiPup's Android notifications through ADB.
- This uses Android's package-level notification AppOp, so it affects all PiPup notification channels.

## 0.1.4.0

- Added `arcane_screen.open_pipup_notification_settings`, which uses ADB to open PiPup's Android notification settings so its notification sound can be changed on the device.

## 0.1.3.9

- Fixed a Main screen flash when switching directly between pages.

## 0.1.3.8

- Added previous / next controls and horizontal swipe navigation between pages.

## 0.1.3.7

- Restored the Main screen limits to 8 chips and 6 big buttons, with its fixed two-column button layout. Page count and per-page content stay independent.

## 0.1.3.6

- Added the main screen's exit control to every page.

## 0.1.3.5

- Increased the number of pages per screen from seven to eight.

## 0.1.3.4

- Kept custom row sizes and per-row headings on pages only; main screen buttons use a fixed seven-column layout.
- Added optional per-row headings for page buttons and page entities. For example, set row sizes to `[7, 2]` and row headers to `["", "Upstairs"]` to label the second row.
- Fixed row sizes and section headings not being included in screen feed data.

## 0.1.3.3

- Added an Export / import configuration option to copy screen options and pages between configured screens.
- Export JSON from the source screen, then import it on the destination screen. Import replaces the destination's current options.
- Import keeps newly added option keys automatically, so option additions do not need a matching transfer-code allowlist update.

## 0.1.3.2

- Removed practical caps on buttons, chips, and page entities. Rows display up to seven items.
- Added configurable row sizes and optional section headers to pages.
- Buttons can select entities from any Home Assistant domain; cover buttons open or close based on the cover state.
- Added JSON script data support. In **Main screen** options, enter an object keyed by script entity ID. For example:

  ```json
  {
    "script.cleaning": {
      "option": "sweeping",
      "segments": [4, 5, 6, 2]
    },
    "script.full_clean": {
      "option": "sweeping_and_mopping",
      "segments": [6]
    }
  }
  ```
  Each value is passed to Home Assistant under the `variables` field required by `script.turn_on`. The script can reference keys directly in templates, for example `{{ option }}` or `{{ segments }}`. The same mapping works for script buttons on pages.

- A long press on a light button raises its brightness.

### Configure row sizes

In Main screen options, set **Button row sizes** to a JSON list such as `[5, 7]`. This puts five buttons on the first row and seven on the second. Remaining buttons are placed on rows of seven. Leave the field empty to use seven per row throughout.

On a page, **Button row sizes** and **Entity row sizes** use the same format. **Optional buttons header** and **Optional entities header** set the section headings. Leave those fields empty to use the default headings.
