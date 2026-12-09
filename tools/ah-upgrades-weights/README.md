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

Source: same `Item-Statweights.lua`, `PALADIN[1]` Holy
(sha256 `6fd8358ac0e09bf7d11afd5fcfb4b455dc69469cc9ccef04323debb46cd23997`).

Stats match Cole's box check of Zygor Holy. The fixtures copy under
`/home/box/agent-data/fleet/handoffs/wow/fixtures/2026-12-07-wesso/weights/` was not
reachable when this file was written; compare sha256 there when available.
