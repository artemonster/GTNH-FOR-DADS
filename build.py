#!/usr/bin/env python3
"""Build a queryable SQLite database from NEI's combined recipe export."""

import argparse
from contextlib import closing
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from recipes import handler_key


DATABASE_NAME = "recipes.sqlite3"
DATA_DIR = Path(__file__).resolve().parent / "data"

SCHEMA = """
CREATE TABLE metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE handlers (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    search_key TEXT NOT NULL
);
CREATE TABLE recipes (
    id INTEGER PRIMARY KEY,
    handler_id INTEGER NOT NULL REFERENCES handlers(id),
    eut INTEGER,
    duration_ticks INTEGER,
    total_eu INTEGER,
    payload TEXT NOT NULL
);
CREATE TABLE materials (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    registry_id TEXT NOT NULL,
    damage INTEGER,
    fluid_id TEXT NOT NULL,
    search_text TEXT NOT NULL
);
CREATE TABLE recipe_materials (
    recipe_id INTEGER NOT NULL REFERENCES recipes(id),
    material_id INTEGER NOT NULL REFERENCES materials(id),
    role TEXT NOT NULL CHECK (role IN ('input', 'output', 'return')),
    alternative INTEGER NOT NULL CHECK (alternative IN (0, 1)),
    PRIMARY KEY (recipe_id, material_id, role)
) WITHOUT ROWID;
"""

INDEXES = """
CREATE INDEX recipes_by_handler ON recipes(handler_id);
CREATE INDEX recipes_by_material_role
    ON recipe_materials(material_id, role, alternative, recipe_id);
ANALYZE;
"""


def material_identity(stack):
    name = stack.get("name") or ""
    registry_id = stack.get("strId") or stack.get("FluidName") or ""
    damage = stack.get("Damage")
    tag = stack.get("tag")
    fluid_id = stack.get("gtFluidName") or stack.get("neiFluidName") or ""
    if isinstance(tag, dict):
        fluid = tag.get("Fluid")
        if isinstance(fluid, dict):
            fluid_id = fluid_id or fluid.get("FluidName") or ""
        fluid_id = fluid_id or tag.get("FluidName") or ""
    return name, registry_id, damage, fluid_id


def recipe_materials(recipe):
    materials = {}
    for role, field in (("input", "ingredients"), ("output", "results")):
        for stack in recipe[field]:
            materials[(role, material_identity(stack))] = 0
            for option in stack.get("anyOf", []):
                materials.setdefault((role, material_identity(option)), 1)
            if stack.get("returns"):
                materials[("return", material_identity(stack["returns"]))] = 0
    return materials


def build(dump, database, version, exported_at, exporter, skipped, expected_rows, quests=None):
    digest = hashlib.sha256()
    handlers = {}
    materials = {}
    row_count = 0
    with closing(sqlite3.connect(database)) as db, dump.open("rb") as source:
        db.executescript(SCHEMA)
        db.execute("PRAGMA foreign_keys = ON")
        for line_number, raw in enumerate(source, 1):
            digest.update(raw)
            if not raw.strip():
                continue
            try:
                # The upstream line is retained verbatim apart from its newline.
                payload = raw.decode("utf-8-sig").rstrip("\r\n")
                recipe = json.loads(payload)
                handler = recipe["handler"]
                gt = recipe.get("gt") or {}
                if not isinstance(handler, str) or not handler:
                    raise ValueError("recipe handler is missing")
                entries = recipe_materials(recipe)
            except (TypeError, KeyError, ValueError, AttributeError) as exc:
                raise ValueError(f"{dump.name}:{line_number}: {exc}") from exc

            if handler not in handlers:
                result = db.execute(
                    "INSERT INTO handlers (name, search_key) VALUES (?, ?)",
                    (handler, handler_key(handler)),
                )
                handlers[handler] = result.lastrowid
            row_count += 1
            db.execute(
                "INSERT INTO recipes VALUES (?, ?, ?, ?, ?, ?)",
                (row_count, handlers[handler], gt.get("eut"), gt.get("durationTicks"),
                 gt.get("totalEU"), payload),
            )
            references = []
            for (role, identity), alternative in entries.items():
                name, registry_id, damage, fluid_id = identity
                if not any((name, registry_id, fluid_id)):
                    continue
                if identity not in materials:
                    qualified_id = f"{registry_id}:{damage}" if damage is not None else registry_id
                    search_text = " ".join((name, qualified_id, fluid_id)).casefold()
                    result = db.execute(
                        "INSERT INTO materials (name, registry_id, damage, fluid_id, search_text) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (name, registry_id, damage, fluid_id, search_text),
                    )
                    materials[identity] = result.lastrowid
                references.append((row_count, materials[identity], role, alternative))
            db.executemany("INSERT INTO recipe_materials VALUES (?, ?, ?, ?)", references)
        if not row_count or (expected_rows is not None and row_count != expected_rows):
            raise ValueError(f"Read {row_count:,} recipes. Expected {expected_rows or 'a nonempty dump'}.")
        metadata = {
            "pack": "GT New Horizons",
            "version": version,
            "exported_at": exported_at,
            "exporter": exporter,
            "source_sha256": digest.hexdigest(),
            "recipe_count": str(row_count),
            "handler_count": str(len(handlers)),
        }
        if skipped is not None:
            metadata["exporter_skipped"] = str(skipped)
        db.commit()
        db.executescript(INDEXES)
        if quests is not None:
            from import_quests import import_quests
            metadata.update(import_quests(db, quests))
        db.executemany("INSERT INTO metadata VALUES (?, ?)", metadata.items())
        db.commit()
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity check failed")
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump", type=Path, help="NEI's combined recipes.jsonl")
    parser.add_argument("--quests", type=Path, help="Pack's Better Questing DefaultQuests.json.gz")
    parser.add_argument("--version", required=True, help="Installed GTNH pack version")
    parser.add_argument("--exported-at", required=True, help="Export date as YYYY-MM-DD")
    parser.add_argument("--exporter", default="Not Enough Items combined JSONL")
    parser.add_argument("--skipped", type=int, help="Rows skipped according to the game")
    parser.add_argument("--expected-rows", type=int, help="Recipe count reported by the game")
    parser.add_argument("--output-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output_dir) as temporary:
        database = Path(temporary) / DATABASE_NAME
        metadata = build(
            args.dump, database, args.version, args.exported_at, args.exporter,
            args.skipped, args.expected_rows, args.quests,
        )
        archive = database.with_suffix(".sqlite3.gz")
        with database.open("rb") as source, archive.open("wb") as target:
            with gzip.GzipFile(filename="", fileobj=target, mode="wb", mtime=0) as compressed:
                shutil.copyfileobj(source, compressed)
        destination = args.output_dir / archive.name
        os.replace(archive, destination)
    print(json.dumps(metadata, indent=2))
    print(f"{destination} ({destination.stat().st_size / 2**20:.1f} MiB)")


if __name__ == "__main__":
    main()
