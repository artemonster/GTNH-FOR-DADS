# GTNH recipe and quest explorer

[Back to the README](README.md) · [Recipes](#find-a-recipe) · [Quests](#quest-rewards-and-prerequisites) · [Python API](#python-api) · [Rebuild the database](#rebuild-the-database)

Run these commands from the repository root with Python 3.9 or newer. On Windows, replace `python3` with `python` or `py -3`. The explorer runs offline using only the Python standard library.

```sh
python3 recipes.py stats
```

The first query unpacks `data/recipes.sqlite3.gz` into `data/recipes.sqlite3`. Later queries reuse that file until the archive changes. The bundled snapshot covers GTNH 2.9.3. Updating your Prism instance leaves this snapshot unchanged.

## Find a recipe

Use `makes` to find recipes that produce an item and `uses` to find recipes that consume it. If you’re unsure of the spelling, try `materials` first. For example, the pack uses both “Aluminum” and “Aluminium”.

```sh
python3 recipes.py materials "alum oreberry"
python3 recipes.py makes "Aluminium Dust" --input "Aluminum Oreberry" --exact
```

The second command finds recipe **#163559**. A macerator turns 9 Aluminum Oreberries into 1 Aluminium Dust at 18 EU/t for 300 ticks (15 seconds at base speed).

To check what else a machine needs, search by input and output, then inspect the returned ID.

```sh
python3 recipes.py uses "Saltpeter Dust" --output Nitrogen --machine gt.recipe.electrolyzer --exact
python3 recipes.py show 240949 --json
```

Recipe **#240949** also needs 3 Empty Cells. For 5 Saltpeter Dust, you get 1,000 L of Nitrogen, 3 Oxygen Cells and 1 Potassium Dust.

### Narrow the results

| Goal | Command or option |
| --- | --- |
| Search by output or input | `makes` and `uses` also work as `get-recipes` and `get-usage`. Pair `makes` with `--input` or `uses` with `--output`. |
| Match a specific material | Searches ignore case and match all words as substrings. `--exact` matches both materials by full display name, registry ID, `mod:item:damage` or fluid ID. |
| Filter by machine | `--machine "blast furnace"` matches part of a handler name, even with `--exact`. Run `handlers` to find IDs such as `gt.recipe.blastfurnace`. |
| Filter by power | `--max-eut 128` keeps recorded rates from 0 to 128 EU/t. Add `--include-unrated` to keep entries with no recorded rate, including many crafting recipes. |
| Exclude alternative ingredients | `--primary-only` skips matches found only in slot alternatives. |
| Page through results | The default page has 12 results. Use `--limit 12 --offset 12` for the next page. |

```sh
python3 recipes.py makes "steel ingot" --exact
python3 recipes.py makes "hot titanium ingot" --machine "blast furnace" --json
python3 recipes.py uses "sulfuric acid" --machine "chemical reactor"
python3 recipes.py machine "assembler" --max-eut 32 --limit 5
python3 recipes.py handlers
```

## Check CropsNH crosses

```sh
python3 recipes.py cross Allium "Pink Tulip"
python3 recipes.py cross Dandelion Dandelion
```

Supply two to four adjacent plants, repeating a name for multiple copies. Fixed crosses take priority. A shared mutation pool lists possible candidates. Check soil and light requirements before planting. See [AGENTS.md](AGENTS.md#cropsnh) for more examples.

## Quest rewards and prerequisites

Start with an item name, then use the returned quest ID. For example, the Drawer
Controller is a reward for **Simple Storage System** in **Basic Automation**.

```sh
python3 recipes.py rewards "Drawer Controller" --exact
python3 recipes.py quest 1635
python3 recipes.py prereqs 1635 --depth 9
python3 recipes.py tasks "Aluminium Oreberry Seeds" --exact
python3 recipes.py quests "AE2" --chapter "Applied Energistics"
python3 recipes.py quests "ender pearl" --text --limit 5
python3 recipes.py quest "Enderbloom" --json
```

- `quests` searches titles and optionally descriptions with `--text`. Pass just
  `--chapter "Basic Automation"` to browse a chapter. `tasks` finds requested items
  and fluids. `rewards` finds direct items and choices, with quantities. All three
  support `--chapter`, `--limit`, `--offset`, `--exact` and `--json`.
- `quest` accepts a numeric quest ID, UUID or unique full title. It shows direct
  prerequisites, task groups, rewards, connected quests and the description.
  Use `--json` for structured details or `--raw` for the original Better Questing record
  including item NBT. IDs are strings in the quest API.
- `prereqs` lists the target at depth 0 and follows parent links breadth-first.
  Each quest appears once. Each row still names all direct parents, even at the depth
  boundary. Omit `--depth` for the complete graph. AND, OR and XOR belong to each
  individual quest. Some quests also complete others through a reward.
- Item lookup accepts a display name, registry ID, `mod:item:damage`, Ore Dictionary
  key or subtype such as `cropsnh:enderbloom`. Labels use NEI and selected NBT fields.
  In this snapshot 275 of 19,302 item and fluid entries use a registry fallback
  (`name_source=id`). Try the registry ID if a name search comes up empty.

## Read a recipe record

Run `makes` to find production routes and `uses` to find where a material is required. Then inspect the matching recipe IDs with `show --json` to verify amounts, alternatives, circuits, and byproducts. Search intermediate outputs individually for multi-stage production chains. Reference the pack version, handler name, and database recipe IDs when reporting results. Recipe IDs are local to this export and independent of quest IDs.

- `ingredients` and `results` describe each handler’s exposed stacks. `anyOf` groups valid options for a single slot. `returns` records a tool or container returned from the input slot when the exporter provides it.
- For a direct fluid stack, `neiFluidName` is the fluid ID and `Count` is its amount in litres. The original exporter commonly writes large-integer NBT counts as strings such as `"144L"`. Item stacks have `strId`, `Damage`, and `Count`, with additional NBT in `tag` when present.
- For a zero-count Programmed Circuit, report its configuration as a required setting. For example, recipe 130310 calls for a Programmed Circuit set to 12.
- `gt.eut`, `gt.durationTicks`, and `gt.totalEU` are the exported base energy rate, duration in game ticks, and total energy. At normal game speed there are 20 ticks per second. `--max-eut` includes recipes with a recorded nonnegative rate at or below the supplied value.
- Coverage follows NEI’s crafting handlers in the export session. Shaped grid coordinates and some handler-specific requirements such as coil heat, research, multiblock restrictions, and other information shown only in tooltips can be absent. Use the in-game NEI entry to verify any such requirement when the data has no corresponding field.

## Python API

```python
import recipes

names = recipes.find_materials("alum oreberry")
sources = recipes.get_recipes("Aluminium Dust", ingredient="Aluminum Oreberry", exact=True)
uses = recipes.get_usage("Saltpeter Dust", product="Nitrogen", exact=True, max_eut=128)
record = recipes.get_recipe(240949)
crosses = recipes.get_crosses("Allium", "Pink Tulip")
hits = recipes.get_rewards("Drawer Controller", exact=True)
quest = recipes.get_quest(hits[0]["id"])
chain = recipes.get_prerequisites(quest["id"], depth=9)
tasks = recipes.get_tasks("Enderbloom Seeds", exact=True)
chapter = recipes.find_quests(chapter="Basic Automation", limit=50)
for recipe in uses:
    print(recipe["id"], recipe["handler"], recipe.get("gt"))
```

Recipe searches return lists of original NEI dictionaries with an added local `id`.
`get_recipe` returns one dictionary or `None`. `find_materials` returns names and IDs.
The lookup functions accept `db=path` for a different SQLite file. The default path is relative
to the module. `get_recipes` and `get_usage` accept `machine`, `exact`, `primary_only`,
`max_eut`, `include_unrated`, `limit` (default 12) and `offset` (default 0).
Use `find_recipes(machine="assembler", limit=5)` to search by handler alone.
For custom SQL, `with recipes.open_database() as db:` provides a read-only connection.

## Database snapshot

This database comes from the **All Handler Recipes → Combined** export in Not Enough Items (NEI), run in a fresh Creative world in the Prism Launcher GTNH 2.9.3 instance on 2026-12-14. The database preserves each exported recipe as JSON and indexes ingredients, results, ingredient alternatives, and NEI handler names. [GTNH 2.9.3 release](https://github.com/GTNewHorizons/GT-New-Horizons-Modpack/releases/tag/2.9.3) · [NEI exporter](https://github.com/GTNewHorizons/NotEnoughItems/pull/1126)

The export contains 288,992 entries from 317 handlers. Of these, 286,717 expose at least one input or output. The database also preserves informational entries with no exported stacks.

The same archive includes the pack's default Better Questing book with 3,798 quests,
46 chapters and 5,440 prerequisite links. It contains no player progress.

The expanded file is ordinary SQLite. Tables include `recipes` (source JSON and optional EU/t and duration), `handlers`, `materials`, `recipe_materials` (input, output, or return and primary/alternative), and `metadata` (version, counts, and source SHA-256).

Quest tables include `quests`, `chapters`, `quest_chapters`, `quest_items`,
`quest_prerequisites` and `quest_completions`. The two source hashes in `metadata`
identify the NEI dump and the questbook file. The quest and chapter payloads retain
all original fields.

## Rebuild the database

Open the modpack in a fresh world and let NEI finish loading. Go to **Inventory → NEI Options (wrench) → Tools → Data Dumps → All Handler Recipes → Combined**. Wait for NEI to finish writing `.minecraft/dumps/recipes.jsonl`, then build a fresh archive with the actual pack version and date.

```sh
python3 build.py /path/to/.minecraft/dumps/recipes.jsonl --version 2.9.3 --exported-at 2026-12-14 --quests /path/to/.minecraft/config/betterquesting/DefaultQuests.json.gz
```

Use the default questbook from the matching pack version. Omitting `--quests` builds
a recipe-only database. If available, pass NEI’s reported counts with `--expected-rows`
and `--skipped`. The compressed database is 34.4 MiB. Git ignores the expanded cache.
Run `python3 -m unittest` for the bundled 2.9.3 snapshot.
