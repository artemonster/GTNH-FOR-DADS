"""Index a GTNH Better Questing DefaultQuests.json.gz alongside the NEI tables."""

import base64
from collections import defaultdict
import gzip
import hashlib
import json
import re
import struct
import uuid


SCHEMA = """
CREATE TABLE quests (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL,
    quest_logic TEXT NOT NULL, task_logic TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE chapters (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, position INTEGER NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE quest_chapters (
    quest_id TEXT REFERENCES quests, chapter_id TEXT REFERENCES chapters,
    PRIMARY KEY (quest_id, chapter_id)
) WITHOUT ROWID;
CREATE TABLE quest_prerequisites (
    quest_id TEXT REFERENCES quests, prerequisite_id TEXT REFERENCES quests,
    PRIMARY KEY (quest_id, prerequisite_id)
) WITHOUT ROWID;
CREATE INDEX quest_children ON quest_prerequisites(prerequisite_id);
CREATE TABLE quest_completions (
    quest_id TEXT REFERENCES quests, reward_index INTEGER, completed_id TEXT REFERENCES quests,
    PRIMARY KEY (quest_id, reward_index)
) WITHOUT ROWID;
CREATE TABLE quest_items (
    quest_id TEXT NOT NULL REFERENCES quests, role TEXT NOT NULL, group_index INTEGER NOT NULL,
    slot INTEGER NOT NULL, name TEXT NOT NULL, registry_id TEXT NOT NULL, damage INTEGER,
    quantity INTEGER NOT NULL, ore_dict TEXT NOT NULL, variant TEXT NOT NULL, name_source TEXT NOT NULL,
    PRIMARY KEY (quest_id, role, group_index, slot)
) WITHOUT ROWID;
CREATE INDEX quest_items_by_role ON quest_items(role, name);
"""


def identifier(high, low):
    # Legacy numbers and UUIDs coexist. Never round the signed 64-bit halves via float.
    return str(low) if high == 0 else str(uuid.UUID(bytes=struct.pack(">qq", high, low)))


def quest_id(obj):
    return identifier(obj["questIDHigh:4"], obj["questIDLow:4"])


def clean(text):
    return re.sub("§[0-9a-fk-or]", "", text, flags=re.I)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def variant(tag):
    """Resolve common NBT subtypes in both NEI and Better Questing notation."""
    for key in ("crop", "type", "track"):
        value = tag.get(key) or tag.get(key + ":8")
        if isinstance(value, str):
            return value
    genome = tag.get("Genome") or tag.get("Genome:10") or {}
    chromosomes = genome.get("Chromosomes") or genome.get("Chromosomes:9")
    if chromosomes:
        first = chromosomes[0] if isinstance(chromosomes, list) else chromosomes.get("0:10", {})
        return first.get("UID0") or first.get("UID0:8") or ""
    return ""


class Labels:
    def __init__(self, db, quests):
        self.names = defaultdict(set)
        for name, item, damage, fluid in db.execute(
                "SELECT name, registry_id, damage, fluid_id FROM materials WHERE name != ''"):
            self.names[item or fluid, damage].add(name)
        # A registry ID + damage alone conflates every CropsNH seed, bee or sapling.
        ambiguous = set()
        for q in quests:
            for group in [*q["tasks:9"].values(), *q["rewards:9"].values()]:
                for field in ("requiredItems:9", "rewards:9", "choices:9"):
                    for stack in group.get(field, {}).values():
                        key = stack["id:8"], stack["Damage:2"]
                        if len(self.names[key]) > 1:
                            ambiguous.add(key)
        db.execute("CREATE TEMP TABLE ambiguous (item TEXT, damage INTEGER, PRIMARY KEY(item,damage))")
        db.executemany("INSERT INTO ambiguous VALUES (?,?)", sorted(ambiguous))
        self.variants = defaultdict(set)
        for payload, in db.execute("""
            SELECT payload FROM recipes WHERE id IN (
                SELECT rm.recipe_id FROM materials m JOIN recipe_materials rm ON rm.material_id=m.id
                JOIN ambiguous a ON m.registry_id=a.item AND m.damage=a.damage
                WHERE rm.alternative=0
            )
        """):
            recipe = json.loads(payload)
            for stack in recipe["ingredients"] + recipe["results"]:
                subtype = variant(stack.get("tag") or {})
                key = stack.get("strId"), stack.get("Damage")
                if key not in ambiguous or not stack.get("name"):
                    continue
                if key[0] == "cropsnh:genericSeed" and recipe["handler"] != "cropsnhCrops":
                    continue
                if subtype or not stack.get("tag"):
                    self.variants[key + (subtype,)].add(stack["name"])
        db.execute("DROP TABLE temp.ambiguous")

    def resolve(self, stack, item, damage, subtype):
        candidates = self.names[item, damage]
        if len(candidates) > 1 and (subtype or not stack.get("tag:10")):
            candidates = self.variants[item, damage, subtype]
        if len(candidates) == 1:
            return next(iter(candidates)), "nei"
        display = stack.get("tag:10", {}).get("display:10", {}).get("Name:8")
        if display:
            return clean(display), "display"
        # Keep unresolved or ambiguous identities searchable without guessing a variant.
        fallback = item if damage is None else f"{item}:{damage}"
        return fallback + (f" [{subtype}]" if subtype else ""), "id"


def import_quests(db, path):
    source = path.read_bytes()
    book = json.loads(gzip.decompress(source) if source.startswith(b"\x1f\x8b") else source)
    quests = list(book["questDatabase:9"].values())
    chapters = list(book["questLines:9"].values())
    if not quests or not chapters:
        raise ValueError("Empty Better Questing questbook")
    db.executescript(SCHEMA)
    labels = Labels(db, quests)
    for q in quests:
        props = q["properties:10"]["betterquesting:10"]
        db.execute("INSERT INTO quests VALUES (?,?,?,?,?,?)", (
            quest_id(q), clean(props["name:8"]), clean(props["desc:8"]),
            props["questLogic:8"], props["taskLogic:8"], encode(q)))
    for chapter in chapters:
        cid = identifier(chapter["questLineIDHigh:4"], chapter["questLineIDLow:4"])
        props = chapter["properties:10"]["betterquesting:10"]
        db.execute("INSERT INTO chapters VALUES (?,?,?,?)",
                   (cid, clean(props["name:8"]), chapter["order:3"], encode(chapter)))
        db.executemany("INSERT INTO quest_chapters VALUES (?,?)",
                       ((quest_id(ref), cid) for ref in chapter["quests:9"].values()))
    for q in quests:
        qid = quest_id(q)
        db.executemany("INSERT INTO quest_prerequisites VALUES (?,?)",
                       ((qid, quest_id(ref)) for ref in q["preRequisites:9"].values()))
        for group in [*q["tasks:9"].values(), *q["rewards:9"].values()]:
            index = group["index:3"]
            if group.get("rewardID:8") == "bq_standard:questcompletion":
                target = identifier(*struct.unpack(">qq", base64.urlsafe_b64decode(group["questID:8"])))
                db.execute("INSERT INTO quest_completions VALUES (?,?,?)", (qid, index, target))
            for field, role in (("requiredItems:9", "task"), ("requiredFluids:9", "fluid"),
                                ("rewards:9", "reward"), ("choices:9", "choice")):
                for slot, stack in enumerate(group.get(field, {}).values()):
                    item = stack.get("id:8") or stack["FluidName:8"]
                    damage = stack.get("Damage:2")
                    subtype = variant(stack.get("tag:10", {}))
                    label, source_type = labels.resolve(stack, item, damage, subtype)
                    db.execute("INSERT INTO quest_items VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                        qid, role, index, slot, label, item, damage, stack.get("Count:3", stack.get("Amount:3")),
                        stack.get("OreDict:8", ""), subtype, source_type))
    return {
        "questbook_sha256": hashlib.sha256(source).hexdigest(),
        "quest_count": str(len(quests)), "chapter_count": str(len(chapters)),
        "prerequisite_count": str(db.execute("SELECT count(*) FROM quest_prerequisites").fetchone()[0]),
    }
