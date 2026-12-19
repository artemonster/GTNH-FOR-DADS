#!/usr/bin/env bash
# GTNH stable modern-Java Prism in-place updater (SteamOS / Windows Git Bash).
# Put in the instance directory or its .minecraft directory. Close Prism first.
# On Windows/WSL invoke from outside the instance tree. On SteamOS any cwd is fine.
# Usage: bash update-gtnh.sh [--force]
set -Eeuo pipefail
shopt -s dotglob nullglob

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '\n==> %s\n' "$*"; }
force=0
case "${1:-}" in
  '') ;;
  --force) force=1 ;;
  *) fail 'Usage: bash update-gtnh.sh [--force]' ;;
esac
[[ $# -le 1 ]] || fail 'Too many arguments'
for cmd in curl unzip tar grep sort cp mv mktemp; do
  command -v "$cmd" >/dev/null || fail "Missing command: $cmd"
done

# Resolve relative to the script, not the current working directory.
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
script_path="$script_dir/${BASH_SOURCE[0]##*/}"
inst=$script_dir
if [[ ${inst##*/} == .minecraft || ${inst##*/} == minecraft ]]; then
  inst=$(cd -- "$inst/.." && pwd -P)
fi
[[ -f "$inst/instance.cfg" && -f "$inst/mmc-pack.json" ]] || fail 'Not a Prism instance'
# Dolphin can run shell scripts without a terminal. On a local KDE desktop,
# open Konsole for visible progress and keep it open after success or failure.
# Do not do this for SSH or for an invocation that already has a terminal.
if [[ ! -t 1 && -z ${SSH_CONNECTION:-} && -z ${SSH_TTY:-} &&
      -z ${GTNH_UPDATER_TERMINAL:-} && ( -n ${DISPLAY:-} || -n ${WAYLAND_DISPLAY:-} ) ]] &&
   command -v konsole >/dev/null 2>&1; then
  export GTNH_UPDATER_TERMINAL=1
  exec konsole --hold -e bash "$script_path" "$@"
fi

# A calling shell inside the instance can block directory renames on Windows.
# Changing the updater's own cwd cannot release the parent shell's cwd.
# Native Linux allows directory renames even when a shell has its cwd inside.
windows_host=0
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) windows_host=1 ;;
esac
if [[ -n ${WSL_INTEROP:-} || -n ${WSL_DISTRO_NAME:-} ]] ||
   grep -qi microsoft /proc/sys/kernel/osrelease 2>/dev/null; then
  windows_host=1
fi
if (( windows_host )); then
  case "$(pwd -P)/" in
    "$inst/"*)
      printf 'Run from outside the instance directory so full restoration can rename it.\n' >&2
      printf '  cd %q\n  bash %q\n' "$(dirname -- "$inst")" "$script_path" >&2
      exit 1 ;;
  esac
fi
# The updater itself always works outside the instance.
cd -- "$(dirname -- "$inst")"
mc=.minecraft
[[ -d "$inst/$mc" ]] || mc=minecraft
[[ -d "$inst/$mc/mods" && -d "$inst/$mc/config" ]] || fail 'Missing mods/config'
# Do not inadvertently switch an old Java 8 pack to a modern-Java pack.
if [[ ${inst##*/} != *Java_17-* && ! -f "$inst/.gtnh-version" ]] &&
   ! compgen -G "$inst/libraries/lwjgl3ify*forgePatches.jar" >/dev/null &&
   ! compgen -G "$inst/patches/me.eigenraven.lwjgl3ify.*" >/dev/null; then
  fail 'Cannot identify modern-Java GTNH instance'
fi
if command -v pgrep >/dev/null && pgrep -ix prismlauncher >/dev/null 2>&1; then
  fail 'Close Prism Launcher and Minecraft before updating'
fi
if command -v tasklist.exe >/dev/null && tasklist.exe 2>/dev/null | grep -qi '^prismlauncher\.exe[[:space:]]'; then
  fail 'Close Prism Launcher and Minecraft before updating'
fi

# Detect the installed version before planning the next safe hop.
current=''
if [[ -f "$inst/.gtnh-version" ]]; then
  current=$(tr -d '\r\n' < "$inst/.gtnh-version")
  [[ $current =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail 'Invalid installed-version stamp'
elif [[ -f "$inst/$mc/config/txloader/load/mainmenu/version.txt" ]]; then
  current=$(tr -d '\r\n' < "$inst/$mc/config/txloader/load/mainmenu/version.txt")
fi
if [[ ! $current =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  [[ ${inst##*/} =~ ([0-9]+\.[0-9]+\.[0-9]+)($|_Java_17-[0-9]+$) ]] || fail 'Cannot identify installed stable version'
  current=${BASH_REMATCH[1]}
fi

# Read official stable modern-Java Prism links, including historical releases.
# Numeric-only versions exclude RCs, betas, nightlies and April Fools builds.
# Cross-check history against the current downloads page; fail closed if the
# history is stale or incomplete rather than jumping over a release series.
url_pattern='https://downloads\.gtnewhorizons\.com/Multi_mc_downloads/GT_New_Horizons_[0-9]+\.[0-9]+\.[0-9]+_Java_17-[0-9]+\.zip'
page=$(curl -fsSL --retry 3 --connect-timeout 20 https://www.gtnewhorizons.com/downloads/)
mapfile -t urls < <(printf '%s\n' "$page" | grep -Eo "$url_pattern" | sort -u)
[[ ${#urls[@]} -eq 1 ]] || fail 'Could not identify exactly one latest stable modern-Java Prism ZIP'
latest_url=${urls[0]}
history=$(curl -fsSL --retry 3 --connect-timeout 20 https://www.gtnewhorizons.com/version-history/)
mapfile -t urls < <(printf '%s\n' "$history" | grep -Eo "$url_pattern" | sort -u)
declare -A release_urls=()
for candidate in "${urls[@]}"; do
  [[ $candidate =~ GT_New_Horizons_([0-9]+\.[0-9]+\.[0-9]+)_Java_17-[0-9]+\.zip$ ]] || fail 'Invalid historical release URL'
  v=${BASH_REMATCH[1]}
  [[ ! ${release_urls[$v]+present} ]] || fail "Ambiguous archive for GTNH $v"
  release_urls[$v]=$candidate
done
[[ ${#urls[@]} -gt 0 ]] || fail 'No stable releases found in version history'
mapfile -t versions < <(printf '%s\n' "${!release_urls[@]}" | sort -V)
latest=${versions[${#versions[@]}-1]}
[[ ${release_urls[$latest]} == "$latest_url" ]] || fail 'Version history disagrees with latest downloads page'
[[ ${release_urls[$current]+present} ]] || fail "Installed stable version $current is absent from version history; refusing to guess"
[[ $(printf '%s\n%s\n' "$current" "$latest" | sort -V | tail -n 1) == "$latest" ]] || fail 'Refusing to downgrade'

# GTNH calls 2.8 and 2.9 major release series. Take exactly one hop:
#   1. Latest patch within the installed series, if not already there.
#   2. Otherwise the next series' .0 release (never its latest patch).
#   3. Stop after the hop, allowing the user to migrate their worlds.
series=${current%.*}
series_latest=$current
for v in "${versions[@]}"; do
  if [[ ${v%.*} == "$series" ]]; then series_latest=$v; fi
done
version=$series_latest
if [[ $current == "$series_latest" && $current != "$latest" ]]; then
  IFS=. read -r major minor patch <<< "$current"
  version="$major.$((10#$minor + 1)).0"
  [[ ${release_urls[$version]+present} ]] || fail "Required next series release $version unavailable; refusing to skip it"
fi
url=${release_urls[$version]}
log "GTNH $current -> $version (latest stable: $latest)"
if [[ $current == "$version" && $force == 0 ]]; then
  echo 'Already up to date. Use --force to reinstall.'
  exit 0
fi
if [[ $version != "$latest" ]]; then
  printf 'Intermediate migration step. Only %s will be installed during this run.\n' "$version"
fi

# Outside instances/ so Prism never sees a partial instance and the backup
# cannot accidentally include itself. Keep every successful full backup.
parent=$(dirname -- "$inst")
backupdir="$(dirname -- "$parent")/GTNH-Backups"
mkdir -p -- "$backupdir"
lock="$backupdir/.${inst##*/}.update-lock"
mkdir -- "$lock" || fail "Another update is running (or stale lock: $lock)"
work=''
backup=''
committed=0
live_started=0
# Restore the entire pre-update snapshot.
# Extract before moving the live instance so a failed extraction cannot make
# the existing directory disappear. Never overlay a backup onto a mixed tree.
restore_full() {
  local restored="$work/restore" failed="$work/failed-instance"
  printf '\nUpdate failed; restoring entire instance from backup...\n' >&2
  rm -rf -- "$work/extract" "$work/pack.zip" || return 1
  mkdir -- "$restored" || return 1
  tar -xzf "$backup" -C "$restored" || return 1
  [[ -f "$restored/instance.cfg" && -f "$restored/mmc-pack.json" &&
     -d "$restored/$mc/mods" && -d "$restored/$mc/config" ]] || return 1
  # Leave the failed tree intact until the complete restored tree is in place.
  mv -T -- "$inst" "$failed" || return 1
  if ! mv -T -- "$restored" "$inst"; then
    mv -T -- "$failed" "$inst" || true
    return 1
  fi
  printf 'Entire pre-update instance restored. Update did not complete.\n' >&2
}
cleanup() {
  local rc=$?
  trap - EXIT
  trap '' HUP INT TERM
  # Work outside the instance before a directory rename.
  cd -- "$backupdir" || true
  if (( rc != 0 && live_started && ! committed )); then
    if ! restore_full; then
      printf 'Automatic full restore failed. Backup: %s\nRecovery files: %s\nDo not launch the instance until it is restored.\n' "$backup" "$work" >&2
      work='' # keep all recovery material
    fi
  fi
  if [[ -n $work ]]; then rm -rf -- "$work" || true; fi
  if [[ -n $backup ]]; then rm -f -- "$backup.partial" || true; fi
  rmdir -- "$lock" || true
  if (( rc != 0 )) && [[ -n $backup && -f $backup ]]; then
    printf 'Full pre-update backup: %s\n' "$backup" >&2
  fi
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
work=$(mktemp -d "$backupdir/.update.XXXXXXXX")

log "Downloading $version"
curl -fL --retry 3 --connect-timeout 20 -o "$work/pack.zip" "$url"
log 'Extracting pack (file-by-file progress follows)'
mkdir -- "$work/extract"
# Some packs contain duplicate or case-colliding paths. Never prompt;
# match the original Python updater by letting later archive entries win.
unzip -o "$work/pack.zip" -d "$work/extract" </dev/null
log 'Validating extracted pack'
pack="$work/extract"
if [[ ! -f "$pack/mmc-pack.json" ]]; then
  roots=("$pack"/*)
  [[ ${#roots[@]} -eq 1 && -d ${roots[0]} ]] || fail 'Unexpected ZIP layout'
  pack=${roots[0]}
fi
src="$pack/.minecraft"
[[ -f "$pack/mmc-pack.json" && -d "$src/mods" && -d "$src/config" ]] || fail 'Not a complete Prism pack'
[[ -n $(find "$src/mods" -maxdepth 1 -type f -name '*.jar' -print -quit) ]] || fail 'Pack has no mod JARs'

# Preserve known user data even if the new pack ships default copies.
# JourneyMap and resource packs are merged (user files win on collisions).
log 'Preserving personal map, resource pack and config data in staging'
for entry in journeymap resourcepacks; do
  if [[ -d "$src/$entry" && -d "$inst/$mc/$entry" ]]; then
    cp -a -- "$inst/$mc/$entry/." "$src/$entry/"
  fi
done
for rel in vendingmachine/favourites shaders.properties; do
  if [[ -e "$inst/$mc/config/$rel" ]]; then
    mkdir -p -- "$(dirname -- "$src/config/$rel")"
    rm -rf -- "$src/config/$rel"
    cp -a -- "$inst/$mc/config/$rel" "$src/config/$rel"
  fi
done

# Full compressed backup. A failed backup aborts before any live changes.
backup="$backupdir/${inst##*/}_${current}_$(date +%Y%m%d-%H%M%S)_${work##*.}.tar.gz"
log "Backing up entire instance to $backup"
tar -czf "$backup.partial" -C "$inst" .
mv -- "$backup.partial" "$backup"

# Verify the completed backup before modifying the live instance.
log 'Verifying full backup'
tar -tzf "$backup" >/dev/null

# Replace each pack-owned entry rather than overlaying obsolete mod/config
# files. No per-file rollback: any failure restores the complete snapshot.
replace() {
  local rel=$1 from=$2 dst="$inst/$1"
  rm -rf -- "$dst"
  if [[ -n $from ]]; then mv -- "$from" "$dst"; fi
}
declare -A ships_root=()
for entry in libraries patches; do
  ships_root[$entry]=0
  if [[ -e "$pack/$entry" ]]; then ships_root[$entry]=1; fi
done
ships_serverutilities=0
if [[ -e "$src/serverutilities" ]]; then ships_serverutilities=1; fi
log 'Updating pack files in place'
live_started=1
for path in "$src"/*; do
  entry=${path##*/}
  case "$entry" in
    backups|ESM|saves|schematics|screenshots|shaderpacks|TCNodeTracker|visualprospecting|BotaniaVars.dat|localconfig.cfg|options.txt|optionsnf.txt|optionsshaders.txt|servers.dat|servers.dat_old|apply-leisure-config.sh|update-gtnh.sh)
      # Keep existing user files; install a default only if none exists.
      [[ ! -e "$inst/$mc/$entry" && ! -L "$inst/$mc/$entry" ]] || continue ;;
  esac
  replace "$mc/$entry" "$path"
done
for path in "$pack"/*; do
  entry=${path##*/}
  case "$entry" in .minecraft|minecraft|instance.cfg|.gtnh-version|update-gtnh.sh) continue ;; esac
  replace "$entry" "$path"
done
# Remove obsolete optional pack directories absent from the new release.
for entry in libraries patches; do
  if [[ ${ships_root[$entry]} == 0 ]]; then replace "$entry" ''; fi
done
if [[ $ships_serverutilities == 0 ]]; then replace "$mc/serverutilities" ''; fi

# Publish the version only after the pack update succeeds.
printf '%s\n' "$version" > "$work/version"
replace .gtnh-version "$work/version"
committed=1
log "Updated successfully to GTNH $version"
printf 'Backup: %s\n' "$backup"
if [[ $version != "$latest" ]]; then
  printf 'Before running the updater again, launch Minecraft, load and save each world, then close Minecraft and Prism.\n'
  printf 'An intermediate release may require an older Java runtime; check the selected archive: %s\n' "${url##*/}"
else
  printf 'Launch Minecraft to the main menu once, close it, then run apply-leisure-config.sh manually if desired.\n'
fi
