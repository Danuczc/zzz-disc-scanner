# Source audit

Checked on 28 December 2026.

## samsaq/ZZZ-Scanner @ ed260460ea84a749ae835ad7e835b72fea9217f3

Read as reference only; nothing was copied. Confirmed in `imageScanner.py`: the output is a top-level JSON array, the
slot comes from the screenshot's file name, and set names are matched to the nearest of 16 old names with no threshold.

## ZOD or ZOOD

| Source | What it shows |
|---|---|
| frzyc/genshin-optimizer @ 07f25c1f180a9ee9abcb307bcaca3bae25ae82f0, `Database.ts` | `exportZOOD()` writes `format: "ZOD"`, `version: 1` |
| same commit, `zood-format.ts` | a validator that wants `format: "ZOOD"`; the exporter does not use that name |
| same commit, `schema/src/disc.ts` | `upgrades` is the total roll count: S-rank level 15 must total 8 or 9. Unknown enums silently become defaults |
| D1firehail/AdeptiScanner-ZZZ @ 96441078aa0309b94836f4702d901688aae752ff, `Disc.cs` | writes the same six disc fields, no id, lock or location |
| Ch3rryTea/Ch3rryScannerZZZ @ f950eff62f27ae43414d61e4d4108977e2a8647d, `ZodSerializer.cs` and its 73-disc sample | `ZOD`, version 1, the same six fields, unupgraded substats stored as 1 |
| FAE v2 Stash page | the button is called "Import ZOD" and only level 15 discs are saved to the stash |

`exporters/fae_zod.py` therefore writes ZOD version 1 with those six fields, and checks every key against strict lists.

## Sets

30 sets come from the optimizer commit above. Bloodwing Nocturne and Monument of the Star come from its open pull
request 3366 (@ d629a3321005e8ad4895fb9f150b07d1bbe9ee8e). Ch3rryScannerZZZ lists the same 32 keys.

## Screen geometry

Measured on the live 3.4 storage screen at 1920x1080, 100% scaling: 9 columns, 4 visible rows, 135.2 px between columns
and 174.4 px between rows. Clicking a card in the bottom row makes the game scroll one row by itself. An early
mouse-driven version lost a whole row to that, which is why the scanner now moves with the D-pad and compares rows.

## Live verification, 28 December 2026, game 3.4, 1920x1080

A full scan with the S-rank level 15 option visited 54 discs, kept 52 and flagged none. The resulting `fae_zod.json` was
imported into FAE v2. All 52 discs then shown in the stash matched the file: set, slot, main stat, element, every
substat and every upgrade count. FAE does not show the level, but it only keeps level 15 discs.

The packaged 0.2.0 repeated that result on 29 December 2026: 54 visited, 52 kept, none flagged. The attempt before it ended
early, most likely because of the pause bug fixed in 0.3.0.

Not verified live: other resolutions, and a scan down to the last row.
