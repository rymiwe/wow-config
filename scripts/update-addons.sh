#!/usr/bin/env bash
# Refresh community addons (ElvUI, WeakAuras, BadBoy, Questie, OPie, TotemTimers,
# AskMrRobotClassic) to latest upstream versions.
# Doesn't touch our custom addons, bindings, or SavedVariables.
#
# Flavor-aware: defaults to _anniversary_ (unchanged behavior). Pass
# --flavor _classic_era_ to refresh the Classic Era / SoD client instead, or
# --flavor _forever_ for WoW: Forever (1.60.1, Interface 16001, exe Wow.exe).
# The Forever set is ElvUI, Questie, OPie only (WeakAuras has no Forever
# build yet; AMR/TotemTimers unconfirmed). WITH_BARTENDER4=1 also fetches
# Bartender4 (off by default: it duplicates ElvUI's action bars).
# QuestieTrace (ships inside the Questie zip) is skipped unless
# WITH_QUESTIETRACE=1.
# The Era set skips TotemTimers (Anniversary-only patched fork) and scrapes
# the "Classic" AskMrRobot section instead of "TBC".
#
# NOTE: for _classic_era_ this installs the ElvUI DEV BUILD from GitHub (the
# packaged release lags WoW 1.15.9). See the ELVUI_ERA_DEV block below to revert.
#
# Usage:
#   ./scripts/update-addons.sh                              # _anniversary_ (default)
#   ./scripts/update-addons.sh --flavor _classic_era_       # Classic Era / SoD
#   WOWDIR=/path/to/World\ of\ Warcraft ./scripts/update-addons.sh

set -e

OPIE_UPDATE_FAILED=0
FLAVOR="${FLAVOR:-_anniversary_}"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --flavor)   FLAVOR="$2"; shift 2 ;;
        --flavor=*) FLAVOR="${1#*=}"; shift ;;
        *) echo "Unknown argument: $1" >&2; exit 1 ;;
    esac
done

WOWDIR="${WOWDIR:-}"
# Client exe that proves a flavor folder is a real install.
case "$FLAVOR" in
    _forever_) WOW_EXE="Wow.exe" ;;
    *)         WOW_EXE="WowClassic.exe" ;;
esac
# A real install has WowClassic.exe inside the flavor folder; testing only for
# the folder can latch onto a stray/dead <flavor> dir (e.g. an orphaned
# Program Files (x86) shell) and install addons where the game never reads them.
find_wow_dir() {
    if [[ -n "$WOWDIR" && -f "$WOWDIR/$FLAVOR/$WOW_EXE" ]]; then
        echo "$WOWDIR"; return
    fi
    for d in "$HOME"/.steam/steam/steamapps/compatdata/*/pfx/drive_c/Program\ Files\ \(x86\)/World\ of\ Warcraft \
             "$HOME"/.steam/steam/steamapps/compatdata/*/pfx/drive_c/Program\ Files/World\ of\ Warcraft \
             "$HOME"/Games/battlenet/drive_c/Program\ Files\ \(x86\)/World\ of\ Warcraft \
             "$HOME"/.local/share/lutris/runners/wine/*/drive_c/Program\ Files\ \(x86\)/World\ of\ Warcraft \
             "$HOME"/.local/share/lutris/games/world-of-warcraft \
             /Applications/World\ of\ Warcraft \
             "$HOME"/Games/World\ of\ Warcraft \
             "$HOME"/Games/world-of-warcraft \
             "$HOME"/World\ of\ Warcraft; do
        if [[ -f "$d/$FLAVOR/$WOW_EXE" ]]; then echo "$d"; return; fi
    done
    echo "ERROR: Could not find WoW install with '$FLAVOR/$WOW_EXE'. Set WOWDIR=/path." >&2
    exit 1
}

WOW="$(find_wow_dir)"
ADDONS_DIR="$WOW/$FLAVOR/Interface/AddOns"
mkdir -p "$ADDONS_DIR"
echo "Updating addons in: $ADDONS_DIR"

fetch_addon_zip() {
    local name="$1" url="$2"
    if [[ -z "$url" ]]; then
        echo "WARN: $name has no download URL (upstream changed?)" >&2; return 1
    fi
    local tmp; tmp="$(mktemp -t "addon-XXXXXX.zip")"
    if curl -fsSL "$url" -o "$tmp" 2>/dev/null; then
        if unzip -qo "$tmp" -d "$ADDONS_DIR" 2>/dev/null; then
            echo "  Updated $name"
        else
            echo "WARN: $name unzip failed" >&2
        fi
    else
        echo "WARN: $name download failed" >&2
    fi
    rm -f "$tmp"
}

github_latest_zip() {
    curl -fsSL "https://api.github.com/repos/$1/releases/latest" 2>/dev/null \
        | grep -oE '"browser_download_url": *"[^"]+\.zip"' | head -1 \
        | sed -E 's|^.*"(https[^"]+)"|\1|'
}

# Scrape a versioned AskMrRobot Classic zip from the section under the given
# <h6> heading (e.g. "TBC" for Anniversary, "Classic" for Classic Era).
amr_section_zip() {
    local section="$1"
    local page; page="$(curl -fsSL "https://www.askmrrobot.com/addon" 2>/dev/null || true)"
    python3 - "$page" "$section" <<'PY'
import re, sys
html = sys.argv[1] if len(sys.argv) > 1 else ""
section = sys.argv[2] if len(sys.argv) > 2 else ""
m = re.search(
    r'<h6>\s*' + re.escape(section) + r'\s*</h6>.*?href="(https://static3\.askmrrobot\.com/wowaddonclassic/askmrrobot-(\d+)\.zip)"',
    html,
    re.I | re.S,
)
if m:
    print(m.group(1))
PY
}

# --- ElvUI on Classic Era: run the DEVELOPMENT build from GitHub -------------
# WoW 1.15.9 (interface 11509) reworked a lot of Blizzard UI internals. The last
# packaged ElvUI *release* (15.18) targets 1.15.8 and crashes on 1.15.9; the
# devs' git 'main' branch already carries the Era/1.15.9 fixes. So for
# _classic_era_ we install ElvUI straight from github.com/tukui-org/ElvUI.
# >>> We are intentionally on the ElvUI DEV BUILD for Classic Era. <<<
# TO REVERT to the stable Tukui release once it catches up to 1.15.9:
# run with ELVUI_ERA_DEV=0 (or flip the default below) and Era will use the
# same Tukui API fetch as Anniversary.
ELVUI_ERA_DEV="${ELVUI_ERA_DEV:-1}"
install_elvui_github_dev() {
    local url="https://github.com/tukui-org/ElvUI/archive/refs/heads/main.zip"
    local tmp tmpdir
    tmp="$(mktemp -t elvui-XXXXXX.zip)"
    tmpdir="$(mktemp -d)"
    if curl -fsSL "$url" -o "$tmp" 2>/dev/null && unzip -qo "$tmp" -d "$tmpdir" 2>/dev/null; then
        local src="$tmpdir/ElvUI-main" a
        for a in ElvUI ElvUI_Libraries ElvUI_Options; do
            if [[ -d "$src/$a" ]]; then
                rm -rf "$ADDONS_DIR/$a"
                cp -r "$src/$a" "$ADDONS_DIR/$a"
            fi
        done
        # git tree uses an @project-version@ placeholder the packager fills in;
        # replace it so ElvUI's version parsing/display is clean.
        find "$ADDONS_DIR/ElvUI" "$ADDONS_DIR/ElvUI_Libraries" "$ADDONS_DIR/ElvUI_Options" \
            -name '*.toc' -exec sed -i 's/@project-version@/dev/g' {} + 2>/dev/null || true
        echo "  Updated ElvUI (GitHub dev build - Classic Era / 1.15.9)"
    else
        echo "WARN: ElvUI dev-build download failed" >&2
    fi
    rm -rf "$tmp" "$tmpdir"
}

if [[ "$FLAVOR" == "_classic_era_" && "$ELVUI_ERA_DEV" == "1" ]]; then
    install_elvui_github_dev
else
    elvui_url="$(curl -fsSL "https://api.tukui.org/v1/addon/elvui" 2>/dev/null \
        | grep -oE '"url":"[^"]+"' | head -1 | sed -E 's|^"url":"||;s|"$||')"
    fetch_addon_zip "ElvUI"     "$elvui_url"
fi
if [[ "$FLAVOR" != "_forever_" ]]; then
    fetch_addon_zip "WeakAuras" "$(github_latest_zip WeakAuras/WeakAuras2)"
fi
# Questie zip may also ship QuestieTrace; skip it unless opted in.
install_questie_zip() {
    local url="$1"
    if [[ -z "$url" ]]; then
        echo "WARN: Questie has no download URL (upstream changed?)" >&2
        return 0
    fi
    local tmp extract dir base
    tmp="$(mktemp "${TMPDIR:-/tmp}/addon-Questie.XXXXXX.zip")" || return 0
    extract="$(mktemp -d "${TMPDIR:-/tmp}/questie-extract.XXXXXX")" || { rm -f "$tmp"; return 0; }
    if curl -fsSL "$url" -o "$tmp" 2>/dev/null && unzip -qo "$tmp" -d "$extract" 2>/dev/null; then
        for dir in "$extract"/*/; do
            [[ -d "$dir" ]] || continue
            base="$(basename "$dir")"
            if [[ "$base" == "QuestieTrace" && "${WITH_QUESTIETRACE:-0}" != "1" ]]; then
                echo "  Skipping QuestieTrace (set WITH_QUESTIETRACE=1 to install)"
                continue
            fi
            rm -rf "$ADDONS_DIR/$base"
            cp -R "$dir" "$ADDONS_DIR/$base"
        done
        echo "  Updated Questie"
    else
        echo "WARN: Questie download/unzip failed" >&2
    fi
    rm -f "$tmp"
    rm -rf "$extract"
    return 0
}
install_questie_zip "$(github_latest_zip Questie/Questie)"
# BadBoy: Anniversary / Classic Era only (uninstalled from Forever).
if [[ "$FLAVOR" != "_forever_" ]]; then
    fetch_addon_zip "BadBoy"    "$(github_latest_zip funkydude/BadBoy)"
fi

if [[ "$FLAVOR" == "_forever_" && "${WITH_BARTENDER4:-0}" == "1" ]]; then
    fetch_addon_zip "Bartender4" "$(github_latest_zip Nevcairiel/Bartender4)"
fi

# TotemTimers here is a patched TBC fork; Anniversary only.
if [[ "$FLAVOR" == "_anniversary_" ]]; then
    fetch_addon_zip "TotemTimers" "$(github_latest_zip taubut/TotemTimers_Fork)"
fi

# OPie: never delete the installed copy until a candidate zip validates.
# Candidates: (1) townlong-yak scrape (may yield HTML nowadays), (2) CurseForge
# OPie 8.10.4 file id 9672530 via forgecdn (no API key).
opie_zip_ok() {
    local zip="$1"
    local extract sig
    [[ -f "$zip" ]] || return 1
    # ZIP local-file header magic: PK\x03\x04
    sig="$(dd if="$zip" bs=1 count=4 2>/dev/null | od -An -tx1 | tr -d ' \n')"
    [[ "$sig" == "504b0304" ]] || return 1
    extract="$(mktemp -d "${TMPDIR:-/tmp}/opie-validate.XXXXXX")" || return 1
    if unzip -qo "$zip" -d "$extract" 2>/dev/null && [[ -f "$extract/OPie/OPie.toc" ]]; then
        rm -rf "$extract"
        return 0
    fi
    rm -rf "$extract"
    return 1
}

install_opie_safe() {
    local addons_dir="${1:?addons dir required}"
    local candidates=()
    local opie_main opie_ver_path opie_ver_page opie_zip_path
    local url tmp extract backup new_opie installed=0

    opie_main="$(curl -fsSL https://www.townlong-yak.com/addons/opie 2>/dev/null || true)"
    opie_ver_path="$(echo "$opie_main" | grep -oE 'href="/addons/opie/release/[0-9.]+"' | head -1 | sed -E 's|^href="||; s|"$||' || true)"
    if [[ -n "$opie_ver_path" ]]; then
        opie_ver_page="$(curl -fsSL "https://www.townlong-yak.com${opie_ver_path}" 2>/dev/null || true)"
        opie_zip_path="$(echo "$opie_ver_page" | grep -oE 'href="/addons/gate/[a-f0-9]+/opie/OPie-[0-9.]+\.zip"' | head -1 | sed -E 's|^href="||; s|"$||' || true)"
        if [[ -n "$opie_zip_path" ]]; then
            candidates+=("https://www.townlong-yak.com${opie_zip_path}")
        fi
    fi
    candidates+=("https://mediafilez.forgecdn.net/files/9672/530/OPie-8.10.4.zip")

    for url in "${candidates[@]}"; do
        tmp="$(mktemp "${TMPDIR:-/tmp}/opie-candidate.XXXXXX.zip")" || continue
        extract="$(mktemp -d "${TMPDIR:-/tmp}/opie-extract.XXXXXX")" || { rm -f "$tmp"; continue; }
        backup=""
        if curl -fsSL "$url" -o "$tmp" 2>/dev/null && opie_zip_ok "$tmp"; then
            if unzip -qo "$tmp" -d "$extract" 2>/dev/null && [[ -d "$extract/OPie" ]]; then
                new_opie="$extract/OPie"
                if [[ -d "$addons_dir/OPie" ]]; then
                    backup="$addons_dir/OPie.bak-$$"
                    if mv "$addons_dir/OPie" "$backup"; then
                        if mv "$new_opie" "$addons_dir/OPie"; then
                            rm -rf "$backup"
                            echo "  Updated OPie"
                            installed=1
                            rm -f "$tmp"
                            rm -rf "$extract"
                            break
                        else
                            mv "$backup" "$addons_dir/OPie" 2>/dev/null || true
                        fi
                    fi
                else
                    if mv "$new_opie" "$addons_dir/OPie"; then
                        echo "  Updated OPie"
                        installed=1
                        rm -f "$tmp"
                        rm -rf "$extract"
                        break
                    fi
                fi
            fi
        fi
        rm -f "$tmp"
        rm -rf "$extract"
        # failed candidate must not abort under set -e
        true
    done

    if [[ "$installed" -ne 1 ]]; then
        echo "ERROR: OPie update failed; existing OPie left in place" >&2
        OPIE_UPDATE_FAILED=1
    fi
    return 0
}

install_opie_safe "$ADDONS_DIR"

# AskMrRobot: scrape the section matching this flavor. Both TBC and Classic Era
# builds ship as AskMrRobotClassic; the version differs per game version.
case "$FLAVOR" in
    _anniversary_) amr_section="TBC" ;;
    _classic_era_) amr_section="Classic" ;;
    *)             amr_section="" ;;
esac
if [[ -n "$amr_section" ]]; then
    amr_url="$(amr_section_zip "$amr_section")"
    if [[ -n "$amr_url" ]]; then
        fetch_addon_zip "AskMrRobotClassic" "$amr_url"
    else
        echo "WARN: AskMrRobotClassic '$amr_section' download not found" >&2
    fi
fi

echo "Done. /reload in-game to load new versions."
if [[ "$OPIE_UPDATE_FAILED" -eq 1 ]]; then
    exit 1
fi
