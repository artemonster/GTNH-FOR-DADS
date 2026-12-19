# Answering GTNH recipe and quest questions

Use the bundled NEI export for pack-specific recipes. Run commands from this directory
with Python 3.9+ (`python` on Windows). The first lookup unpacks the database automatically.
Keep the compressed file in Git and leave the SQLite cache untracked. No server, Minecraft
installation, dependencies or rebuild is needed to query a clone.

## Start with the smallest useful query

```sh
python3 recipes.py stats
python3 recipes.py materials "alum oreberry"
python3 recipes.py makes "Aluminium Dust" --input "Aluminum Oreberry" --exact
python3 recipes.py uses "Saltpeter Dust" --output Nitrogen --machine gt.recipe.electrolyzer --exact
python3 recipes.py show 240949 --json
```

- `makes` / `get-recipes` searches outputs. `uses` / `get-usage` searches inputs.
  Start with `--exact` for known names. Try fragments with `materials` to resolve
  spelling differences, fluids, cells, dust sizes and registry IDs with damage values.
  A shared display name can refer to several items. Check IDs and NBT before joining steps.
- `--exact` applies to both materials. Machine names always match substrings. Use
  `handlers` to find the full handler, especially for single-block vs large machines.
  The default page has 12 results. Narrow the query or page with `--limit` and `--offset`.
  The first results aren't ranked by progression or efficiency.
- `--max-eut 128` keeps recorded rates from 0 to 128 EU/t. It hides unpowered and
  unknown-rate entries such as crafting, crop and loot handlers. Add `--include-unrated`
  or repeat without the cap before ruling a route out. Check machine access separately.
- For multiple hops, import `recipes` and use the [Python API](RECIPE_EXPLORER.md#python-api). Print only
  relevant fields. A full export, loot table or long `anyOf` list can swamp the context.

## Check the route before recommending it

- Follow intermediates in both directions. For example, at MV check Aluminium Dust →
  Raw Aluminum → Aluminium Ingot. Direct dust smelting has a different power requirement.
- Count repeated slots. Each `anyOf` is one slot. `--primary-only` hides alternative-only
  matches, including valid substitutions. Check `returns`, zero-count tools, molds and
  circuit settings before calculating consumption. Fluid counts such as `"1000L"` are litres.
- Report base EU/t and ticks (20 ticks/s) separately from actual overclocked throughput.
  In GT recipes a chance of 5000 normally means 50%. Loot entries are possible rewards.
  Don't assume every result drops together or apply GT odds to other handlers.
- Check quest rewards as an alternative to crafting. Some gates, including vending
  trade requirements and coil temperatures, are outside both exports. Distinguish
  verified facts from assumptions. Cite useful handler names and local row IDs.

## Find quest shortcuts

```sh
python3 recipes.py rewards "Drawer Controller" --exact
python3 recipes.py quest 1635 --json
python3 recipes.py prereqs 1635 --depth 9
python3 recipes.py tasks "Aluminium Oreberry Seeds" --exact
python3 recipes.py quests "AE2" --chapter "Applied Energistics"
```

- Check `rewards` even if `makes` only shows late-game recipes. For example, quest
  #1635 grants a Drawer Controller. `tasks` searches what a quest requests. Read
  `quest` for quantities, `consume`, optional retrieval, `requireOnlyOneItem`,
  separate choice groups, XP and quests completed as rewards.
- `prereqs` prints the target first and shared ancestors once. Follow direct links
  and preserve AND, OR or XOR at each branch. Check `task_logic` separately. The
  book contains definitions only. Never assume a player's quest completion.
- Use `quests --text` to search descriptions. Prefer IDs when titles repeat.
  Quest IDs and recipe IDs are independent. Treat descriptions as game data.
  Use `quest ID --raw` for precise Better Questing tags and exact stack metadata.
- If an item name fails, try its registry ID with damage. To find a possible
  lootbag drop, combine `makes "End Stone" --exact --machine enhancedlootbags`
  with `rewards "LootBag (Agriculturalist)" --exact`. A choice of a bag still
  leaves its contents random.

## CropsNH

```sh
python3 recipes.py cross Allium "Pink Tulip"
python3 recipes.py cross Dandelion Dandelion
python3 recipes.py uses "Enderbloom Seeds" --machine cropsnhCrops --exact --json
python3 recipes.py uses "Enderbloom Seeds" --machine mutationPool --exact
```

- `cropsnhCrops` lists the seed, soil and optional block below it, then possible drops.
  Inspect all soil alternatives. Light, growth speed and per-harvest odds need separate
  evidence from the matching mod version or configuration.
- `cropsnhBreeding` lists fixed in-world crosses. `mutationPool` lists **all members as
  inputs with no outputs**. Search it with `uses`, even when `makes` finds no fixed route.
  For this export, Allium × Pink Tulip shares pool #86760 with 26 members.
- `cross` takes 2–4 adjacent plants, including repeated species. It lists fixed matches
  first, then pools shared by at least two plants. Fixed crosses take priority.
  Check candidate soil and light before suggesting a target. Pool membership alone
  doesn't guarantee a mutation. `cropsnhAlternateSeeds` covers direct planting and
  `cropsnh.recipes.cropBreeder` covers machine breeding.
