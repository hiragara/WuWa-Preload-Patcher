<p align="center"><img src="assets/icon.png" width="96"></p>

<h1 align="center">WuWa Patcher</h1>

<p align="center">Apply a downloaded <b>Wuthering Waves</b> preload right away, without waiting for the launcher.</p>

> [!WARNING]
> **You can't play after patching until the update goes live.** The patched client is the new version,
> and the servers won't accept it until the maintenance is over. If you want to keep playing,
> use **Separate folder** mode, or **Restore** (in-place mode with backup) to go back.

## What it does

The KuroGames launcher downloads the preload (`krpdiff` patches and new files) into
`<game>\launcherDownload`, but applies it only after the maintenance starts. WuWa Patcher reads the
same manifests and applies the preload itself with the launcher's own `hpatchz.exe`:

- patches every `krpdiff` group and checks each result against the manifest md5;
- copies or hardlinks the new full files, removes obsolete ones;
- **In-place:** updates the version in the launcher config, so the launcher sees the game as up to date;
- can resume after a stop or crash, and can undo an in-place patch.

## Requirements

- Windows 10/11 x64
- The game installed through the official KuroGames launcher
- **The preload fully downloaded** in the launcher (the status says `READY`, not `DOWNLOADING`)
- Free space on the game drive:
  - In-place: about the size of the largest patched file (~20 GB), plus the size of all changed files if **Backup** is on
  - Separate folder: about the size of all patched files (shown as **PATCHED**)

## Usage

1. Download `WuWa Patcher.exe` from [Releases](https://github.com/hiragara/WuWa-Preload-Patcher/releases)
   (or the latest build from [Actions](https://github.com/hiragara/WuWa-Preload-Patcher/actions)).
2. Close the launcher and the game.
3. **Game** — the folder with `Wuthering Waves.exe`, for example
   `D:\Games\KuroGames Launcher\Wuthering Waves Game`. The preload is read from `<game>\launcherDownload`.
4. **Patcher** — `hpatchz.exe` from the launcher folder (`KuroGames Launcher\<version>\hpatchz.exe`).
   It is found automatically. ⚠ The stock HDiffPatch build doesn't work with `krpdiff` (error 109).
5. Pick a mode and options, then click **CHECK** to see whether the preload is complete.
6. Click **PATCH**. Progress and log are shown below; **STOP** can be pressed at any time.

All settings are saved on exit to `%APPDATA%\WuWa Patcher\settings.json`.

## Modes

| Mode | What happens |
|---|---|
| **In-place** | Patches the installed game and sets the new version in `launcherDownloadConfig.json` / `LocalGameResources.json`. Same result as the old "fake index in Fiddler" method. |
| **Separate folder** | Builds the new version in its own folder (`<game> <version>` by default). Unchanged files are hardlinked, so only patched files take space. The installed game and the launcher are not touched — useful for datamining while still playing. |

## Options

Hover over an option in the app for a full explanation.

| Option | Default | Description |
|---|---|---|
| Backup replaced files | on | Moves replaced/deleted files to `_preload_backup_<old>_to_<new>` (in-place). Required for **Restore**. |
| Verify patched files | on | md5 of every patched file. In in-place mode nothing is replaced unless it passes. |
| Use hardlinks | on | Hardlinks instead of copies (same drive only, falls back to copy). |
| Assemble chunks | on | Glues files the launcher left as `*_Chunks/chunk_N`. |
| Verify source files | off | md5 of the installed files before patching. |
| Verify preload download | off | md5 of every downloaded preload file before starting. Slow. |
| Full verify at the end | off | md5 of all files of the new version instead of sizes only. |
| Ignore incomplete preload | off | Start even if some preload files are missing. Not recommended. |

## Restore

In in-place mode with **Backup** on, **RESTORE** puts the old files back, removes the added ones and
restores the launcher config. The game returns to the previous version.

## When the update goes live

- **In-place:** the launcher should see the game as already updated. If it offers a file check or repair, let it run.
- **Separate folder / not patched:** the launcher applies the preload as usual.

## Troubleshooting

| Problem | Fix |
|---|---|
| `hpatchz returned 109 … privateReservedDataSize` | You are using the stock HDiffPatch. Point **Patcher** to the launcher's `hpatchz.exe`. |
| `preload is not ready` | Wait until the launcher finishes the preload download. |
| `not enough disk space` | Free up space on the game drive, or turn off **Backup**. |
| `source file has wrong size` | The game is modified or a different version. Repair the game in the launcher. |
| Stopped / crashed in the middle | Just click **PATCH** again — finished groups are skipped. |
| A large file looks "stuck" | Big paks (5–20 GB) take a few minutes each; watch the second progress bar. |

## Build from source

```bat
pip install -r requirements.txt pyinstaller
build.bat
```

The exe is written to `dist\WuWa Patcher.exe`. GitHub Actions builds it on every push to `main`;
pushing a `v*` tag creates a release with the exe attached.

## Disclaimer

Unofficial tool, not affiliated with KURO GAMES. It only uses files the official launcher has already
downloaded, but it changes the game files — use at your own risk.
