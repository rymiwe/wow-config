# ah-upgrades weight profiles

Derived JSON only. Do not commit Zygor Lua sources here.

Pass each file with `--weights`. The tool does not load this directory unless you point
`--weights` at it.

## zygor-ret.json

Source: ZygorGuidesViewerForever `Data-Forever/Item-Statweights.lua`, `PALADIN[3]` Retribution
(sha256 `6fd8358ac0e09bf7d11afd5fcfb4b455dc69469cc9ccef04323debb46cd23997`).

`itemtypes` carries Zygor's cloth/leather/mail `-40` / plate `40` rule. The tool applies
`Item-ItemScore.lua` score adjust (~576-601) and validity (~717-728); `Item-Upgrades.lua`
`IsUpgrade` rejects `valid=false`, so those armor pieces are not ranked as upgrades past
the level cap.

## zygor-holy.json

Source: ZygorGuidesViewerForever 1.6.37691 `Data-Forever/Item-Statweights.lua`,
`PALADIN[1]` Holy (box copy of `Item-Statweights.lua` sha256
`6fd8358ac0e09bf7d11afd5fcfb4b455dc69469cc9ccef04323debb46cd23997`).

Byte-identical copy of the zygor-holy fixtures file (sha256 `e0c16fe2200b5ffd2c17b3a5c95328d4f2c459a46c7089ebd352139edc17af82`), fix7c.
The source citation lives here, not in the JSON, so the JSON stays identical to the
fixtures copy. Stats match the Zygor PALADIN [1] Holy block. `white_weight` 0.0005 is
Zygor's 0.1 x lowest positive weight (see `white_weight_note` in the JSON).
