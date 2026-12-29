# ZZZ Drive Disc Scanner

Reads the Drive Discs in your Zenless Zone Zero storage and exports them for [FAE](https://zfae.net), so you do not have to
type them in. Windows only, free and open source.

![The disc wall after a scan](docs/wall.png)

> **Read this first.** The scanner takes screenshots and presses the D-pad of a virtual controller. It does not touch the
> game's memory, files or network traffic, and it cannot equip, lock, discard or dismantle anything. It is still
> automation, and nobody can promise you that HoYoverse allows it. Use it at your own risk. This is a fan project and is
> not affiliated with HoYoverse.

## Set up once

1. Download the ZIP from [Releases](https://github.com/Danuczc/zzz-disc-scanner/releases) and extract all of it to a normal
   folder, not Program Files.
2. Install the virtual controller driver, [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases/latest). It works, but its
   makers no longer update it.
3. Start `ZZZDiscScanner.exe`. A setup check tells you whether anything is missing.

**Windows shows "Windows protected your PC".** The app is not signed, because certificates cost money. Choose More info, then
Run anyway. Some antivirus programs also distrust unsigned apps. Every release lists a SHA-256 checksum, and you can check
that GitHub built the file from this code with `gh attestation verify <file> --repo Danuczc/zzz-disc-scanner`.

The window needs Microsoft Edge WebView2, which Windows 11 and almost every Windows 10 already have.

## Scan

1. In the game, at a 16:9 resolution such as 1920x1080, open **Storage > Drive Discs**, sorted by highest level first. If
   the game is not in English, choose its language in **Settings**.
2. **Read selected disc** checks that text is read correctly. **Test 4 rows** checks that the controller moves through the grid.
3. **Scan inventory** does the real scan. After the countdown, leave the mouse, keyboard and controller alone.

![The countdown](docs/countdown.png)

With **Only S-rank level 15** switched on, the scan finishes the first row that contains a lower disc and stops there.

**Move the mouse to pause.** Holding a key works too. The window comes back with **Resume** and **Stop**, and resuming counts down again. Switching to
another window also pauses.

## Review

Every disc appears in the same spot it has in your storage. A disc marked **!** could not be read with certainty.
**Correct this disc** works on any disc and shows its screenshot next to a form that only accepts discs that can exist.

![Correcting a disc](docs/correct.png)

- **New** marks discs that were not in the last complete scan. **Gone** lists the ones that disappeared.
- Search and filter by set, slot, main stat or substat.
- **History** opens earlier scans. After an update, **Add older scans** copies them over from the old version's folder.
- Arrow keys move, Enter corrects, `/` searches. In the form, `+` and `−` change the upgrades and Ctrl+Enter saves.

## Check the accuracy

**Settings > Accuracy check** compares your scan with the discs that your showcased agents wear, and notes who wears what. The
showcase has to be public in the game. Your UID is sent to [Enka.Network](https://enka.network) for this, and only when you
press **Compare**.

## Game languages

English is tested in the game. German, Spanish, French, Indonesian, Portuguese, Vietnamese, Russian, Thai, Korean, Japanese and
both Chinese scripts are **new and only tested with redrawn screenshots**. Try **Read selected disc** first, and please
[report](https://github.com/Danuczc/zzz-disc-scanner/issues) how it went. Anything unclear is marked, never guessed. The last
seven need a text model of 8 to 17 MB, which is downloaded once when you choose the language.

## Bring the discs into FAE

**Import into FAE** copies the file's path and opens FAE. On your Stash page there, choose **Import ZOD** and paste the path as
the file name.

**FAE treats every import as your whole inventory.** A disc from an earlier import that is missing from the new one is
removed from your stash. That is why the button only appears once a scan is complete and nothing is marked.

## Files

Each scan gets its own folder in `scans`, next to the app.

| File | Contents |
|---|---|
| `fae_zod.json` | ZOD version 1, for FAE |
| `scan_data.json` | the old ZZZ-Scanner list format |
| `*.partial.json` | the same, from a scan that was stopped, failed or still has marked discs |
| `records.json`, `state.json`, `crops` | everything read, why the scan counts as complete, and the screenshots |

## If something goes wrong

| Message or symptom | What to do |
|---|---|
| Drive Disc storage is not on screen | Open the storage page and check **Settings > Game language** |
| ViGEmBus is not installed | Install the driver above, then try again |
| Unknown set | The game added a set. The app offers to add it once Enka lists it. Until then its discs stay marked |
| Not 16:9 | Change the resolution, or use **Settings > Calibrate** and drag the four boxes |
| A lower disc comes before an S-rank level 15 disc | Sort by level, highest first, or switch the option off |
| Anything else | Open an issue and add the last lines of `scans/scanner.log` |

**Tested on** Windows 10 with the game at 1920x1080, version 3.4. 2560x1440 and 1280x720 are only tested with resized
screenshots.

**Privacy.** Your scans stay on your PC. The app goes online for three things: it asks GitHub for new versions and new sets
(you can switch that off), downloads a text model from ModelScope if your language needs one, and sends your UID to
Enka.Network if you use the accuracy check. There are no accounts, no tracking and no ads.

## Develop

See [CONTRIBUTING.md](CONTRIBUTING.md). `python scripts/demo.py` opens the window without the game.

The code is under the [MIT licence](LICENSE). It does not cover the game's artwork; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
