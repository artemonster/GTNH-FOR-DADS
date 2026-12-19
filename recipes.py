#!/usr/bin/env python3
"""Look up GT New Horizons recipes and quests. Uses the Python standard library only."""

import argparse
from contextlib import closing, contextmanager
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import questbook


DATABASE = Path(__file__).resolve().parent / "data" / "recipes.sqlite3"


def handler_key(name):
    return re.sub(r"[\W_]+", "", name.casefold())


def unpack(database):
    archive = database.with_suffix(database.suffix + ".gz")
    if database.exists() and (
        not archive.exists() or database.stat().st_mtime_ns >= archive.stat().st_mtime_ns
    ):
        return
    if not archive.is_file():
        raise FileNotFoundError(f"Missing database archive: {archive}")
    fd, temporary = tempfile.mkstemp(prefix=".recipes-", dir=database.parent)
    try:
        with os.fdopen(fd, "wb") as target, gzip.open(archive, "rb") as source:
            shutil.copyfileobj(source, target)
        os.replace(temporary, database)
    finally:
        Path(temporary).unlink(missing_ok=True)


@contextmanager
def open_database(path=DATABASE):
    """Unpack once if needed, then open a read-only connection."""
    path = Path(path).resolve()
    unpack(path)
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        yield db


def decode(row):
    return {"id": row[0], **json.loads(row[1])}


def get_recipe(recipe_id, *, db=DATABASE):
    """Return one full NEI record, or None for an unknown recipe ID."""
    with open_database(db) as conn:
        row = conn.execute("SELECT id, payload FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
        return decode(row) if row else None


def get_recipes(term, *, ingredient=None, **options):
    """Find producers of term, optionally requiring an input. See find_recipes for options."""
    return find_recipes(product=term, ingredient=ingredient, **options)


def get_usage(term, *, product=None, **options):
    """Find uses of term, optionally requiring an output. See find_recipes for options."""
    return find_recipes(ingredient=term, product=product, **options)


def validate_page(limit, offset):
    if limit < 1 or offset < 0:
        raise ValueError("limit must be positive and offset cannot be negative")


def find_quests(term="", *, kind="quests", chapter=None, exact=False, text=False,
                limit=12, offset=0, db=DATABASE):
    """Search titles, or set kind to rewards or tasks for item matches."""
    validate_page(limit, offset)
    with open_database(db) as conn:
        return questbook.find(conn, term, kind, chapter, exact, text, limit, offset)


def get_rewards(term, **options):
    """Find quests granting an item or offering it as a choice."""
    return find_quests(term, kind="rewards", **options)


def get_tasks(term, **options):
    """Find quests with a matching item or fluid task."""
    return find_quests(term, kind="tasks", **options)


def get_quest(ref, *, raw=False, db=DATABASE):
    """Look up one quest by ID or unique full title."""
    with open_database(db) as conn:
        return questbook.detail(conn, ref, raw)


def get_prerequisites(ref, *, depth=None, db=DATABASE):
    """List the target and its prerequisite graph once per quest."""
    with open_database(db) as conn:
        return questbook.prerequisites(conn, ref, depth)


def material_match(term, exact):
    term = term.strip().casefold()
    if not term:
        raise ValueError("Provide an item name, fluid name, or registry ID.")
    if exact:
        return """? IN (lower(m.name), lower(m.registry_id), lower(m.fluid_id),
                        lower(m.registry_id) || ':' || m.damage)""", [term]
    words = term.split()
    return " AND ".join("instr(m.search_text, ?) > 0" for _ in words), words


def find_materials(term, *, exact=False, limit=12, offset=0, db=DATABASE):
    """Resolve names and registry IDs without loading recipe payloads."""
    validate_page(limit, offset)
    conditions, binds = material_match(term, exact)
    with open_database(db) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(f"""
            SELECT name, registry_id, damage, fluid_id FROM materials m
            WHERE {conditions}
            ORDER BY lower(name) <> ?, length(name), name, id LIMIT ? OFFSET ?
        """, [*binds, term.strip().casefold(), limit, offset])
        return [dict(row) for row in rows]


def find_recipes(*, product=None, ingredient=None, machine=None, exact=False,
                 primary_only=False, max_eut=None, include_unrated=False,
                 limit=12, offset=0, db=DATABASE):
    """Return a page of full recipe dicts. All supplied filters must match.

    exact applies to both materials. primary_only excludes alternative-only
    matches. include_unrated keeps missing EU/t values under a power cap.
    """
    validate_page(limit, offset)
    if max_eut is not None and max_eut < 0:
        raise ValueError("max_eut cannot be negative")
    if include_unrated and max_eut is None:
        raise ValueError("include_unrated requires max_eut")
    filters = []
    matches = []
    joins = []
    ranks = []
    binds = []
    for role, term in (("output", product), ("input", ingredient)):
        if term is None:
            continue
        conditions, material_binds = material_match(term, exact)
        if primary_only:
            conditions += " AND rm.alternative = 0"
        matches.append(f"""
            {role}_matches AS (
                SELECT rm.recipe_id,
                       min(rm.alternative * 2 + (lower(m.name) <> ?)) AS relevance
                FROM materials m
                JOIN recipe_materials rm ON rm.material_id = m.id
                WHERE rm.role = ? AND {conditions}
                GROUP BY rm.recipe_id
            )
        """)
        binds.extend([term.strip().casefold(), role, *material_binds])
        joins.append(f"JOIN {role}_matches ON {role}_matches.recipe_id = r.id")
        ranks.append(f"{role}_matches.relevance")
    if machine is not None:
        machine = handler_key(machine)
        if not machine:
            raise ValueError("Provide a machine name or handler ID.")
        filters.append("instr(h.search_key, ?) > 0")
        binds.append(machine)
    if max_eut is not None:
        filters.append("(r.eut BETWEEN 0 AND ? OR r.eut IS NULL)" if include_unrated
                       else "r.eut BETWEEN 0 AND ?")
        binds.append(max_eut)
    prefix = "WITH " + ", ".join(matches) if matches else ""
    rank = " + ".join(ranks) + ", " if ranks else ""
    where = f"WHERE {' AND '.join(filters)}" if filters else ""
    sql = f"""{prefix}
        SELECT r.id, r.payload
        FROM recipes r JOIN handlers h ON h.id = r.handler_id {' '.join(joins)}
        {where}
        ORDER BY {rank}r.eut IS NULL, abs(r.eut), r.id
        LIMIT ? OFFSET ?
        """
    with open_database(db) as conn:
        return [decode(row) for row in conn.execute(sql, [*binds, limit, offset])]


def get_crosses(*parents, db=DATABASE):
    """Return fixed CropsNH crosses and shared pools for two to four plants."""
    if not 2 <= len(parents) <= 4:
        raise ValueError("Supply 2 to 4 parent plants, repeating a name for two copies.")

    def crop_id(stack):
        return stack["tag"]["crop"].casefold()

    with open_database(db) as conn:
        rows = [decode(row) for row in conn.execute("""
            SELECT r.id, r.payload FROM recipes r JOIN handlers h ON h.id = r.handler_id
            WHERE h.name IN ('cropsnhCrops', 'cropsnhBreeding', 'mutationPool')
            ORDER BY h.name, r.id
        """)]
    names = {}
    for row in rows:
        if row["handler"] == "cropsnhCrops":
            seed = row["ingredients"][0]
            key = crop_id(seed)
            name = seed["name"].casefold()
            for alias in (name, name.removesuffix(" seeds"), key, key.split(":")[-1]):
                names[alias] = key
    plants = []
    for parent in parents:
        key = parent.strip().casefold()
        if key not in names:
            raise ValueError(f"Unknown crop {parent!r}. Use the CropsNH seed name or crop ID.")
        plants.append(names[key])
    results = []
    for row in rows:
        if row["handler"] == "cropsnhCrops":
            continue
        members = {crop_id(s) for s in row["ingredients"]}
        if row["handler"] == "cropsnhBreeding":
            if members.issubset(plants):
                results.append(row)
        elif sum(plant in members for plant in plants) >= 2:
            results.append(row)
    return results


def print_stack(stack):
    fluid_id = stack.get("gtFluidName") or stack.get("neiFluidName")
    name = stack.get("name") or stack.get("strId") or fluid_id or "unnamed stack"
    count = stack.get("Count")
    label = name
    if count is not None:
        unit = "L" if fluid_id else "x"
        if fluid_id and isinstance(count, str):
            count = count.removesuffix("L")
        label = f"{count} {unit} {name}"
    if stack.get("anyOf"):
        label += f" ({len(stack['anyOf'])} listed options)"
    if stack.get("chance") is not None:
        label += f" [chance={stack['chance']}]"
    if stack.get("returns"):
        label += f" [returns {print_stack(stack['returns'])}]"
    return label


def print_recipes(recipes, as_json, has_more=False):
    if as_json:
        print(json.dumps(recipes, ensure_ascii=False, indent=2))
        return
    for recipe in recipes:
        info = recipe.get("gt") or {}
        power = ""
        if "eut" in info and "durationTicks" in info:
            power = f" | {info['eut']} EU/t | {info['durationTicks']} ticks"
        print(f"#{recipe['id']}  {recipe['handler']}{power}")
        if recipe["handler"] == "mutationPool":
            print("  Members  " + ", ".join(s["name"] for s in recipe["ingredients"]))
            continue
        print("  In   " + (", ".join(map(print_stack, recipe["ingredients"])) or "(none listed)"))
        print("  Out  " + (", ".join(map(print_stack, recipe["results"])) or "(none listed)"))
    if not recipes:
        print("No matching recipes.")
    if has_more:
        print("More matches are available. Use --offset to see the next page.")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DATABASE, help="Override the SQLite file path")
    commands = parser.add_subparsers(dest="command", required=True)
    questbook.add_commands(commands)
    commands.add_parser("stats", help="Show database provenance and row counts")
    commands.add_parser("handlers", help="List recipe handlers with counts")
    show = commands.add_parser("show", help="Show one recipe by database ID")
    show.add_argument("id", type=int)
    show.add_argument("--json", action="store_true", help="Show every exported detail")
    cross = commands.add_parser("cross", help="Find fixed CropsNH crosses and shared mutation pools")
    cross.add_argument("parents", nargs="+", help="Two to four crop names, one per plant")
    cross.add_argument("--json", action="store_true", help="Return original NEI records with IDs")
    materials = commands.add_parser("materials", help="Find item and fluid names and IDs")
    materials.add_argument("term")
    materials.add_argument("--exact", action="store_true")
    materials.add_argument("--limit", type=int, default=12)
    materials.add_argument("--offset", type=int, default=0)
    materials.add_argument("--json", action="store_true")
    aliases = {"makes": ["get-recipes"], "uses": ["get-usage"]}
    for command, help_text in (
        ("makes", "Find recipes that produce an item or fluid"),
        ("uses", "Find recipes that use an item or fluid, including alternatives"),
        ("machine", "List recipes in matching NEI handlers"),
    ):
        sub = commands.add_parser(command, aliases=aliases.get(command, []), help=help_text)
        sub.set_defaults(command=command)
        if command == "machine":
            sub.add_argument("machine", help="Part of the machine or handler name")
        else:
            sub.add_argument("term", help="Item or fluid name, or registry ID with optional damage")
            sub.add_argument("--machine", help="Filter by machine or handler name")
            if command == "makes":
                sub.add_argument("--input", dest="ingredient", help="Also require this input")
            else:
                sub.add_argument("--output", dest="product", help="Also require this output")
            sub.add_argument("--exact", action="store_true", help="Require full names or IDs for both materials")
            sub.add_argument("--primary-only", action="store_true", help="Exclude matches found only in anyOf")
        sub.add_argument("--limit", type=int, default=12)
        sub.add_argument("--offset", type=int, default=0)
        sub.add_argument("--max-eut", type=int, help="Limit to recorded base EU/t at or below this value")
        sub.add_argument("--include-unrated", action="store_true", help="With --max-eut also keep missing EU/t")
        sub.add_argument("--json", action="store_true", help="Return full recipe objects as JSON")
    args = parser.parse_args()
    try:
        if args.command in ("quests", "quest", "rewards", "tasks", "prereqs"):
            with open_database(args.db) as db:
                questbook.run(db, args)
        elif args.command in ("stats", "handlers"):
            with open_database(args.db) as db:
                if args.command == "stats":
                    print(json.dumps(dict(db.execute("SELECT key, value FROM metadata")), indent=2))
                else:
                    for name, count in db.execute(
                        "SELECT h.name, count(*) FROM handlers h "
                        "JOIN recipes r ON r.handler_id = h.id GROUP BY h.id ORDER BY lower(h.name)"
                    ):
                        print(f"{count:>7,}  {name}")
        elif args.command == "show":
            record = get_recipe(args.id, db=args.db)
            print_recipes([record] if record else [], args.json)
        elif args.command == "cross":
            print_recipes(get_crosses(*args.parents, db=args.db), args.json)
        else:
            validate_page(args.limit, args.offset)
            search = {"makes": get_recipes, "uses": get_usage, "machine": find_recipes,
                      "materials": find_materials}[args.command]
            options = {k: v for k, v in vars(args).items() if k not in ("command", "json")}
            options["limit"] += 1
            rows = search(**options)
            page = rows[:args.limit]
            if args.command == "materials":
                if args.json:
                    print(json.dumps(page, ensure_ascii=False, indent=2))
                else:
                    for row in page:
                        item = row["registry_id"]
                        if item and row["damage"] is not None:
                            item += f":{row['damage']}"
                        print("  ".join(filter(None, (row["name"], item, row["fluid_id"]))))
                    if not page:
                        print("No matching materials.")
                    if len(rows) > args.limit:
                        print("More matches are available. Use --offset to see the next page.")
            else:
                print_recipes(page, args.json, len(rows) > args.limit)
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
