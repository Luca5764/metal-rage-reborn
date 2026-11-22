---
title: "Launcher & client setup"
---

# Launcher & client setup

[Project page](./) · [How to read these notes](how-to-read.html)

Notes on settings a player or a launcher can apply to the Taiwanese client (*鐵影特攻 Online*), a few in-game changes, and running the client under Wine, written in November 2026. Conventions and evidence labels are in [How to read these notes](how-to-read.html).

**Conclusions only: no server code, no raw logs, no network addresses.**

---

## 1. Launcher-side fixes (settings a player or a launcher can apply)

None of these change a game file. A launcher can apply 1.1-1.3 by itself; below is what one does, written as steps you can put in a guide or a script. 1.4 is a one-time machine setting, not applied by the launcher.

### 1.1 First start opens in a window
- File `data\System\MetalRage.ini`, section `[WinDrv.WindowsClient]`, key `StartupFullscreen`.
- If it reads as true, set it to `False`. The original client archive I started from ships it as `True`.
- Do this **once per install**, on the first start only. A player who later switches back to full screen keeps full screen. The launcher leaves a marker file next to the game after the first change and never touches the key again.
- Change only the value after `=`. Leave the other lines, the comments and the line endings as they are. The launcher reads and writes the file byte for byte (as ISO-8859-1) for that reason. If the key is missing, it adds nothing.

### 1.2 Keep the window framed and on screen in windowed mode
What the launcher does while the game runs, whenever the player has chosen windowed mode (with a stock client, that means `StartupFullscreen=False`):
- Find the game window: a visible top-level window of the game process whose class name ends in `UnrealWWindowsViewportWindow`.
- If its style lacks `WS_CAPTION | WS_THICKFRAME`, add both back (and `WS_MAXIMIZEBOX`, if another tool removed it earlier).
- Keep the client area at the size the game set: take `GetClientRect`, run `AdjustWindowRectEx` with the new style to get the outer size.
- Place the window in the **work area** of the monitor it is on (`MonitorFromWindow(MONITOR_DEFAULTTONEAREST)` + `GetMonitorInfo().rcWork`): centred if it fits, otherwise at the work area's top-left, so the title bar can always be reached.
- Apply with `SetWindowPos(..., SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW)`.
- If `WS_EX_TOPMOST` is left over from full screen, clear it: `SetWindowPos(HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)`.
- Only touch a window that has stopped changing: read style and rectangle, wait 500 ms, read again, skip this round if anything differs. A minimised window is left alone.
- `MetalRage.exe` runs elevated (its manifest asks for administrator). Windows does not let a non-elevated process restyle an elevated process's window, so the helper has to run elevated too.

### 1.3 Turn SEHOP off for the game exe
- From an elevated prompt:
  `reg add "HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\MetalRage.exe" /v DisableExceptionChainValidation /t REG_DWORD /d 1 /f`
- The key is the exe's file name. If the exe is renamed, use the new name.
- Why: with SEHOP on, the process ends inside the exe's packer stub at `MetalRage.exe+0x53808` before the client is ready. I saw `0xC0000409` there on Windows 11. With SEHOP off for the exe, it starts normally.
- Tested on Windows 11 build 26200 with two different exe builds: with the value removed, the client exited before it was ready both times.

### 1.4 Turn off local crash dumps for the game exe (freezes of 140-270 ms)
- Symptom: the game freezes for 140-270 ms, often a few times in a row, and `%LOCALAPPDATA%\CrashDumps` collects files of about 29 MB named after `MetalRage.exe`.
- Cause: the client raises access violations that it handles itself. The dumps I parsed were `0xC0000005` at address `0x3`, outside every loaded module. If the key `HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps` exists, Windows writes a local dump for each of these exceptions. Some third-party programs create that key; on my machine it was a Bluetooth audio driver. While `WerFault.exe` writes the dump, every thread of the game is suspended.
- Measured on Windows 11 with WPR: all of the game's ~50 threads suspended together 6 times in 30 s, 140-273 ms each, exactly while `WerFault.exe` was active.
- Adding the exe to WER's `ExcludedApplications` list did not help: `WerFault.exe` still attached. Stopping the WER service made the freezes go away, but that turns WER off for every program.
- Fix for this exe only (other programs keep their crash dumps), from an elevated prompt:
  `reg add "HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\MetalRage.exe" /v DumpCount /t REG_DWORD /d 0 /f`
- After setting it: 90 s of play produced no new dump file (before, every freeze left one).

## 2. In-game changes I made (described only)

These change game files. Here is what each one does and how, so you can do your own version.

### 2.1 Display mode in the settings page
- Stock: Settings → Display has no full-screen switch. `ZPanel_Option_Display` only reads `ISFULLSCREEN` to keep the current state.
- Mine: a three-way **Display mode** (Full screen / Borderless / Windowed), applied at once, no restart. I rebuilt `ZGameMainMenu`: `ZPanel_Option_Display.ApplyOption` sends `SETRES <W>x<H>x<bits>f` for full screen or `SETRES <W>x<H>x<bits>w` for a window, and saves the choice to a config key. Borderless is a window at the monitor's resolution. The launcher reads the key and strips the frame for borderless (fit to the monitor) or puts it back for windowed (section 1.2).
- One `WinDrv.dll` change was needed (stock `WinDrv.dll` sha256 `c82d1a7d48ec49a034f58ea3220a9b722a826f4e545c4ae2542d03609427a867`, ImageBase `0x11100000`). In `UWindowsViewport::ResizeViewport` (`0x11111840`), going full screen sets a flag at `this+0x1c0` (`0x11111b6e`), and nothing ever clears it. Every later windowed resize sees the flag (`0x11111dea`) and ORs the caption and sizing border back onto the window (`0x11111e29` / `0x11111e53`). Once a player has been in full screen, a helper that strips the frame for borderless starts a loop: frame removed → client area grows → `WM_SIZE` → `SetRes` → `ResizeViewport` → frame back.
- My change clears the flag at that test. The branch is still taken exactly when it was before, so the frame comes back once, on the first windowed resize after full screen, and not again until the next trip to full screen.

### 2.2 Resolution list
- The list in Settings → Display (and the in-battle option popup) comes from `ZPanel_Option_Display.DisplayModes[23]`. It is filtered by the console command `SUPPORTEDRESOLUTION WIDTH= HEIGHT= BITDEPTH=`, which matches width and height exactly against the graphics adapter's mode list.
- The stock defaults have no entries for common modern monitors and include a typo, `2580x1600`.
- I kept the array size (23) and changed only the default values, sorted by width then height:
  - removed `960x600`, `1024x640`, `1152x768`, `1280x854`, `1600x1024`, `1920x1536` and `2580x1600`;
  - added `1366x768`, `1536x864`, `2560x1080`, `2560x1440`, `2560x1600`, `3440x1440` and `3840x2160`.

### 2.3 HUD numbers next to the crosshair
- Symptom: above about 1280 pixels wide, the image digits overlap. This affects the artillery and napalm elevation, the damage number of Range weapons, and the observer distance.
- Cause: `ZBase` `W_DefaultWeapon.DrawNum4Texture_UJ` (the only definition, no overrides) draws each digit `fWidth * fScaleX` wide, with `fScaleX = ClipX / 1024`. But it advances `fPosX += OffsetX` without the scale (in three places), and it returns `int(fPosX + fWidth)`, also without the scale.
- My change: `fPosX += OffsetX * fScaleX` in the three places, and `return int(fPosX + fWidth * fScaleX)`. At 1024 wide this is identical to stock. Tested in-game at 2560x1440 on the artillery elevation: the per-digit advance went from 11 px to 27.5 px, which equals the drawn digit width. The degree sign is placed from the return value, so it moves out of the last digit too.

## 3. Wine (Linux)

What I found while trying to run the client under Wine. Each item says what it was tested on. Anything not tested is marked as an inference.

- I tried the **original exe, packer untouched, without any exe patches** on Debian 12 under Wine 8.0 (Debian package) and Wine 11.0 (WineHQ stable).
- Both fail at startup: `Unhandled page fault on read access to 43C8454D at address 43C8454D`.
- A `+seh` trace shows this is the main thread's first and only exception, and the packer stub never installed its own handler.
- Inference: the stub's decrypt-and-jump depends on some Windows detail (PEB / ntdll / exception behaviour) that Wine does not reproduce.
