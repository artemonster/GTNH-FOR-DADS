#!/usr/bin/env bash
# GTNH 2.9 leisure preset. Run with Minecraft/server CLOSED.
# Usage: bash apply-leisure-config.sh [--dry-run] [instance-directory]
# Requires Bash and Python 3 (no downloads or third-party packages).
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  echo 'Python 3 is required (command: python3).' >&2
  exit 1
fi
python3 - "$SCRIPT_DIR" "$@" <<'PYTHON'
__doc__ = "GTNH leisure preset. Close Minecraft before applying."
import datetime
import argparse
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--dry-run', action='store_true')
parser.add_argument('instance_directory', nargs='?', default=sys.argv[1])
args = parser.parse_args(sys.argv[2:])
dry = args.dry_run
root = Path(args.instance_directory).resolve()
if not (root / 'config').is_dir() or not (root / 'serverutilities/serverutilities.cfg').is_file():
    sys.exit('Instance not found. Put this script in .minecraft or pass its directory.')

# Each entry is (relative file, exact key, desired value, optional category).
# Edit this preset to taste. Omitted categories require a globally unique key.
changes = []
def set_values(file, values, category=None):
    for key, value in values.items():
        changes.append((file, key, str(value), category))

set_values('serverutilities/serverutilities.cfg', {
    'S:backup_timer': '3h', 'I:backups_to_keep': 24,
    'B:enable_backups': 'true', 'I:max_folder_size': 0,
})
# Enable home commands and ranks so the teleport timings below take effect.
set_values('serverutilities/serverutilities.cfg', {'B:home': 'true'}, 'commands')
set_values('serverutilities/serverutilities.cfg', {'B:enabled': 'true'}, 'ranks')
# Chunk loading requires chunk claiming to be enabled as well.
set_values('serverutilities/serverutilities.cfg', {
    'B:chunk_claiming': 'true', 'B:chunk_loading': 'true',
}, 'world')
set_values('config/GregTech/Pollution.cfg', {'B:"Activate Pollution"': 'false'})
set_values('config/RandomThings.cfg', {'D:BloodMoonChance': '0.0', 'I:BloodMoonCycle': 0})
set_values('config/darkerer.cfg', {'S:mode': 'DISABLED'})
set_values('config/GregTech/GregTech.cfg', {
    'B:' + key: 'false' for key in (
        'machineExplosions', 'machineFireExplosions', 'machineFlammable',
        'machineNonWrenchExplosions', 'machineRainExplosions',
        'machineThunderExplosions', 'machineWireFire', 'explosiveFoodDamage')
})
set_values('config/GregTech/MachineStats.cfg', {'B:disableMaintenanceChecks': 'true'})
for category in ('block-break-anger', 'friendly-animal-revenge', 'kamikaze'):
    set_values('config/angermod.cfg', {'B:enabled': 'false'}, category)
# Leave AngerMod's helpful spawn protection enabled.
set_values('config/buildcraft/main.cfg', {'B:canEnginesExplode': 'false'})
set_values('config/ExtraUtilities.cfg', {'B:unstableIngotsExplode': 'false'})
# This REDUCES Draconic reactor explosions; it does not eliminate them.
set_values('config/DraconicEvolution.cfg', {'B:EnableBigExplosion': 'false'})
set_values('config/GTNewHorizons/dreamcraft.cfg', {'B:HazardousItems': 'false'})

set_values('config/SpiceOfLife.cfg', {'B:food.modifier.enabled': 'false'})
set_values('config/HungerOverhaul/HungerOverhaul.cfg', {
    'B:addLowStatEffects': 'false', 'B:modifyRegenRateOnLowHealth': 'false',
    'S:hungerLossRatePercentage': 50, 'B:difficultyScalingRespawnHunger': 'false',
    'I:milkedTimeout': 0,
    **{'I:' + key: 1 for key in (
        'breedingTimeoutMultiplier', 'childDurationMultiplier',
        'cactusRegrowthMultiplier', 'cocoaRegrowthMultiplier',
        'cropRegrowthMultiplier', 'dryingRackTimeMultiplier',
        'eggTimeoutMultiplier', 'netherWartRegrowthMultiplier',
        'saplingRegrowthMultiplier', 'sugarcaneRegrowthMultiplier',
        'treeCropRegrowthMultiplier')},
})
set_values('config/nutrition.cfg', {
    'I:deathPenaltyLoss': 0, 'S:decayMultiplier': '0.5', 'B:allowOvereating': 'true',
})
set_values('config/OpenBlocks.cfg', {'B:spawnSkeletons': 'false'})
set_values('config/Thaumcraft.cfg', {
    'B:wuss_mode': 'true', 'B:hard_mode_nodes': 'false',
    'I:biome_taint_spread': 0, 'B:biome_taint_from_flux': 'false',
    'I:research_difficulty': -1,
})

# Preserve ordinary mobs and their drops. Reduce special combat surprises.
# These do NOT make every mob passive.
set_values('config/SpecialMobs.cfg', {
    'D:hostile_pigzombies': '0.0', 'D:hostile_spiders': '0.0',
    'D:creeper_charge_chance': '0.0', 'B:tiny_slime_damage': 'false',
    'B:enderman_griefing': 'false',
})
set_values('config/InfernalMobs.cfg', {'I:eliteRarity': 1000, 'S:mobHealthFactor': '1.0'})
set_values('config/enderzoo/EnderZoo.cfg', {'B:direWolfPackAttackEnabled': 'false'})

def find_key(lines, key, category):
    stack, matches, in_list = [], [], False
    for index, line in enumerate(lines):
        s = line.strip()
        if s.startswith('#') or not s:
            continue
        if in_list:
            if s == '>':
                in_list = False
            continue
        if s.endswith('<'):
            in_list = True
            continue
        if s.endswith('{'):
            stack.append(s[:-1].strip().strip('"'))
            continue
        if s == '}':
            if stack:
                stack.pop()
            continue
        if '=' in s and s.split('=', 1)[0].strip() == key:
            if category is None or (stack and stack[-1] == category):
                matches.append(index)
    if len(matches) != 1:
        raise ValueError(f'{key} ({category or "any category"}): expected one match, found {len(matches)}')
    return matches[0]

originals, edited, errors, summary = {}, {}, [], []
for relative, key, value, category in changes:
    path = root / relative
    try:
        if relative not in originals:
            originals[relative] = path.read_bytes()
            edited[relative] = originals[relative].decode('utf-8').splitlines(keepends=True)
        lines = edited[relative]
        index = find_key(lines, key, category)
        line = lines[index]
        old = line.split('=', 1)[1].strip()
        if old != value:
            ending = '\r\n' if line.endswith('\r\n') else '\n' if line.endswith('\n') else ''
            lines[index] = line.split('=', 1)[0] + '=' + value + ending
            summary.append(f'{relative}: {category + "/" if category else ""}{key}: {old} -> {value}')
    except (OSError, UnicodeError, ValueError) as exc:
        errors.append(f'{relative}: {exc}')

# ServerUtilities ranks use section headers and colon-separated properties.
relative = 'serverutilities/server/ranks.txt'
try:
    originals[relative] = (root / relative).read_bytes()
    lines = originals[relative].decode('utf-8').splitlines(keepends=True)
    edited[relative] = lines
    rank_updates = [
        ('player', 'serverutilities.homes.warmup', '1s'),
        ('player', 'serverutilities.homes.cooldown', '1s'),
        *[(rank, 'serverutilities.homes.cross_dim', 'true')
          for rank in ('player', 'vip', 'admin')],
    ]
    for rank, key, value in rank_updates:
        section, matches = None, []
        for index, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith('[') and stripped.endswith(']'):
                section = stripped[1:-1]
            elif section == rank and ':' in stripped and stripped.split(':', 1)[0] == key:
                matches.append(index)
        if len(matches) != 1:
            raise ValueError(f'[{rank}] {key}: expected one match, found {len(matches)}')
        index = matches[0]
        line = lines[index]
        old = line.split(':', 1)[1].strip()
        if old != value:
            ending = '\r\n' if line.endswith('\r\n') else '\n' if line.endswith('\n') else ''
            lines[index] = line.split(':', 1)[0] + ': ' + value + ending
            summary.append(f'{relative}: {rank}/{key}: {old} -> {value}')
except (OSError, UnicodeError, ValueError) as exc:
    errors.append(f'{relative}: {exc}')

# A custom age-based policy overrides backups_to_keep. Refuse to silently discard it.
backup_lines = edited.get('serverutilities/serverutilities.cfg', [])
match = re.search(r'S:retention_policy\s*<([^>]*)>', ''.join(backup_lines))
if match and any(s.strip() and not s.strip().startswith('#') for s in match[1].splitlines()):
    errors.append('A custom retention_policy is active; review it before using count-based retention.')
if errors:
    sys.exit('No files changed. Config validation failed:\n' + '\n'.join(errors))

outputs = {f: ''.join(lines).encode('utf-8') for f, lines in edited.items()
           if ''.join(lines).encode('utf-8') != originals[f]}
print(f'Instance: {root}')
print('\n'.join(summary) if summary else 'All preset values already match.')
if dry:
    print(f'\nDRY RUN: {len(outputs)} files would change; nothing written.')
elif outputs:
    # Check every input again before writing, then back up ALL affected originals.
    for f in outputs:
        if (root / f).read_bytes() != originals[f]:
            sys.exit(f'No files changed: {f} changed during validation. Close Minecraft and retry.')
    backup = root / 'leisure-config-backups' / datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    for f in outputs:
        target = backup / f
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / f, target)
    def atomic_write(path, data):
        fd, name = tempfile.mkstemp(prefix='.leisure-', dir=path.parent)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(data)
            shutil.copymode(path, name)
            os.replace(name, path)
        finally:
            if os.path.exists(name):
                os.unlink(name)
    written = []
    try:
        for f, data in outputs.items():
            atomic_write(root / f, data)
            written.append(f)
        for f, data in outputs.items():
            if (root / f).read_bytes() != data:
                raise OSError(f'Verification failed: {f}')
    except Exception:
        for f in written:
            atomic_write(root / f, originals[f])
        raise
    print(f'\nApplied and verified {len(outputs)} files. Original files: {backup}')
print('''
After launching your world, run these separately (cheats/operator permission needed):
  /gamerule keepInventory true
  /gamerule mobGriefing false
  /gamerule doFireTick false
  /difficulty easy
For no ordinary hostile mobs, choose /difficulty peaceful instead; mob drops and
combat progression are affected.
Chunk claiming and loading are enabled. Select the chunks to load in the
ServerUtilities claimed-chunks map after joining your team.
Enable cheats manually in-game when needed for JourneyMap waypoint teleport.
Modpack updates may overwrite these settings; rerun the dry run after updating.
''')
PYTHON
