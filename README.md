# GT New Horizons 2.9.3 for busy dads

Is your idea of relaxing solving complicated recipe chains while everyone in your family is asleep? Mine too. Here are the vibecoded utilities I use to play GTNH on Steam Deck.

I especially recommend the Deck if you have a newborn at home. You can suspend the game at a moment’s notice and pick up where you left off without sitting through another GTNH loading screen.

1. [Leisure config](#leisure-config) cuts down on machine accidents, hunger and travel time.
2. [In-place updater](#updater-script) backs up your Prism instance and updates GTNH one release step at a time.
3. [Steam Deck bindings](#steam-deck-bindings) put movement, menus and NEI shortcuts on the controller.
4. [Recipe and quest explorer](#recipe-and-quest-explorer) lets you look up recipes, crop crosses and quest rewards offline.

## Leisure config

`apply-leisure-config.sh` keeps the recipe chains and ordinary mob drops while making it easier to pick up where you left off.

- **Machines** — Disables GregTech pollution, maintenance checks, machine explosions and wire fires. BuildCraft engines and unstable ingots also stop exploding.
- **Food and farming** — Halves hunger loss and nutrition decay, removes the penalty for eating the same food repeatedly and sets crop regrowth and animal breeding time multipliers to 1×.
- **Mobs and magic** — Disables Blood Moons and extra darkness, makes Infernal Mobs rarer and turns off Thaumcraft taint spread. Ordinary hostile mobs still spawn.
- **Travel and chunks** — Enables cross-dimensional `/home` with a one-second warmup and cooldown for players. Join a team and select chunks to keep loaded on the ServerUtilities claimed-chunks map.
- **World backups** — ServerUtilities backs up your world every three hours and keeps the last 24 backups.

In Desktop Mode, close Minecraft and copy [apply-leisure-config.sh](apply-leisure-config.sh) into your instance’s `.minecraft` folder. The script needs Bash and Python 3. Double-click it to apply the preset, or open a terminal in that folder to preview the changes first.

```sh
bash apply-leisure-config.sh --dry-run  # Preview changes without writing files
bash apply-leisure-config.sh            # Apply the preset
```

The script checks all settings before writing and saves the original files in a timestamped folder under `leisure-config-backups/`.

I also run these commands once per world. They require cheats or operator permissions and are separate from the preset.

```
/gamerule keepInventory true
/gamerule mobGriefing false
/gamerule doFireTick false
/difficulty easy
```

I ran them on PC before transferring my world to the Deck.

## Updater script

For **stable, modern-Java GTNH instances in Prism Launcher**. In Desktop Mode, close Minecraft and Prism, copy [update-gtnh.sh](update-gtnh.sh) into the instance’s `.minecraft` folder, then double-click it and choose **Execute**. You can also run `bash update-gtnh.sh` from that folder on Steam Deck.

1. **Pick the next version.** The script checks your installed version against GTNH’s official downloads and version history. It takes the latest patch in your current series first, then the next series’ `.0` release on a separate run. It stops if you’re already up to date.
2. **Back up the entire instance.** The updater downloads and checks the new pack, then creates and verifies a full `.tar.gz` backup in `GTNH-Backups/` alongside Prism’s `instances/` folder. It keeps every backup, so check free space on the Deck.
3. **Replace pack files in place.** Saves, keybinds, JourneyMap data and resource packs carry over. **Extra mods and custom configs can be lost** because the updater replaces `mods/` and `config/`. If installation fails after changes begin, it attempts to restore the full backup.

**Between updates**, launch Minecraft, load and save each world, then close Minecraft and Prism before running the updater again.

**After the final update**, launch to the main menu once and close Minecraft. To restore the [Leisure config](#leisure-config), preview and reapply it manually.

## Steam Deck bindings

Create a custom layout for your GTNH launcher in Steam, then replace the generated template with [keybinds.vdf](keybinds.vdf) or use the bindings below to make your own.

```
MOVEMENT & MOUSE
Left stick — WASD movement
Right trackpad — Mouse / camera
Right trackpad press — Left click (Soft Press, adjusted threshold)
R2 — Left click / attack / mine
L2 — Right click / use / place
L1 / R1 — Scroll up / down
A — Jump
Y — Inventory
B — Backpack (H, rebound in Minecraft)
X — K (spare)

MENUS
View tap — Quest book
View hold — GuideNH
Menu tap — Escape / close GUI / pause
Menu hold — JourneyMap

BACK BUTTONS
L4 — Shift / sneak
L5 — Ctrl
R4 — Space / jump
R5 — Alt

STICKS
L3 (left stick click) — /home macro
R3 (right stick click) — Middle click / sort
Right stick up — Drop item (Q)
Right stick left — Swap offhand (F)
Right stick down — Spawn overlay (F7)
Right stick right — Spare

D-PAD — NEI
Up — Recipes (R)
Down — Uses (U)
Right — Bookmark (A)
Left — Previous recipe (Backspace)

LEFT TRACKPAD — NEI
Up — Craft another batch (Shift+C)
Down — Craft missing / top up (Ctrl+Shift+C)
Left — Find item in nearby storage (T)
Right — Middle click / sort
```

### JourneyMap keyboard fix

To keep the on-screen keyboard from popping up when you open JourneyMap, add these environment variables to your Prism instance.

```
SDL_ENABLE_SCREEN_KEYBOARD=0 SDL_ENABLE_STEAM_SCREEN_KEYBOARD=0
```

## Recipe and quest explorer

I use this when I want to know whether a quest gives me something before I spend the evening crafting it. For example, **Simple Storage System** (quest #1635) rewards a Drawer Controller.

Run these commands from the repository folder with Python 3.9+ (`python` on Windows). The first lookup unpacks the bundled GTNH 2.9.3 database automatically. You don’t need Minecraft or any extra packages.

```sh
python3 recipes.py rewards "Drawer Controller" --exact
python3 recipes.py quest 1635
python3 recipes.py prereqs 1635 --depth 2
```

For recipes, use `makes` to find ways to produce an item and `uses` to see what you can do with it.

```sh
python3 recipes.py makes "Aluminium Dust" --input "Aluminum Oreberry" --exact
python3 recipes.py uses "Saltpeter Dust" --output Nitrogen --exact
```

If ChatGPT or Claude has access to this repository and can run Python, point it to [AGENTS.md](AGENTS.md) and ask something like “How can I make Aluminium Ingots from oreberries at MV?”

See the [full explorer guide](RECIPE_EXPLORER.md) for search filters, crop breeding, the Python API and instructions for rebuilding the database.
