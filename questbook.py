"""Queries for the Better Questing tables in a GTNH recipe database."""

from collections import deque
import json
import sqlite3


def prepare(db):
    if not db.execute("SELECT 1 FROM metadata WHERE key='quest_count'").fetchone():
        raise ValueError("This database has no questbook. Use a combined archive or build with --quests.")
    db.row_factory = sqlite3.Row
    db.create_function("fold", 1, str.casefold)


def resolve(db, ref):
    ref = str(ref).strip().lstrip("#")
    row = db.execute("SELECT id FROM quests WHERE id=?", (ref.lower(),)).fetchone()
    if row:
        return row[0]
    ids = [r[0] for r in db.execute("SELECT id FROM quests WHERE fold(title)=?", (ref.casefold(),))]
    if not ids:
        raise ValueError(f"No quest with ID or exact title {ref!r}. Search with 'quests' first.")
    if len(ids) > 1:
        raise ValueError(f"Multiple quests named {ref!r}. Use one of these IDs: {', '.join(ids)}")
    return ids[0]


def chapters(db, qid):
    return [r[0] for r in db.execute("""
        SELECT title FROM chapters c JOIN quest_chapters qc ON c.id=qc.chapter_id
        WHERE qc.quest_id=? ORDER BY c.position
    """, (qid,))]


def summary(db, qid):
    row = db.execute("SELECT id,title,quest_logic,task_logic FROM quests WHERE id=?", (qid,)).fetchone()
    parents = db.execute("""
        SELECT q.id,q.title FROM quest_prerequisites p JOIN quests q ON q.id=p.prerequisite_id
        WHERE p.quest_id=? ORDER BY q.title,q.id
    """, (qid,))
    return dict(row, chapters=chapters(db, qid), prerequisites=[dict(r) for r in parents])


def find(db, term, kind, chapter, exact, text, limit, offset):
    prepare(db)
    if kind not in ("quests", "rewards", "tasks"):
        raise ValueError("kind must be quests, rewards or tasks")
    if text and kind != "quests":
        raise ValueError("Description search applies to quests only")
    term = term.strip().casefold()
    if not term and (kind != "quests" or not chapter):
        raise ValueError("Provide a search term or a quest chapter")
    filters, params = [], []
    if chapter:
        filters.append("""EXISTS (SELECT 1 FROM quest_chapters qc JOIN chapters c ON c.id=qc.chapter_id
                       WHERE qc.quest_id=q.id AND instr(fold(c.title),?)>0)""")
        params.append(chapter.casefold())
    if kind == "quests":
        fields = ["q.title"]
        if text:
            fields.append("q.description")
        source = "quests q"
    else:
        filters.append("i.role IN ('reward','choice')" if kind == "rewards"
                       else "i.role IN ('task','fluid')")
        fields = ["i.name", "i.registry_id", "i.registry_id || ':' || coalesce(i.damage,'')",
                  "i.ore_dict", "i.variant"]
        source = "quest_items i JOIN quests q ON q.id=i.quest_id"
    if exact:
        filters.append("? IN (" + ",".join(f"fold({f})" for f in fields) + ")")
        params.append(term)
    else:
        haystack = " || ' ' || ".join(fields)
        if term:
            parts = [f"instr(fold({haystack}), ?) > 0" for _ in term.split()]
            filters.append(" AND ".join(parts))
            params.extend(term.split())
    predicate = " AND ".join(filters)
    sql = f"""SELECT q.id FROM {source} WHERE {predicate}
              GROUP BY q.id ORDER BY min(fold({fields[0]})<>?), q.title, q.id LIMIT ? OFFSET ?"""
    results = []
    for qid, in db.execute(sql, [*params, term, limit, offset]):
        data = summary(db, qid)
        if kind != "quests":
            matches = db.execute(f"SELECT i.* FROM {source} WHERE q.id=? AND {predicate}", [qid, *params])
            data["matches"] = [dict(m) for m in matches]
        results.append(data)
    return results


def detail(db, ref, raw=False):
    prepare(db)
    qid = resolve(db, ref)
    desc, payload = db.execute("SELECT description,payload FROM quests WHERE id=?", (qid,)).fetchone()
    source = json.loads(payload)
    if raw:
        return source
    data = summary(db, qid)
    data["description"] = desc
    props = source["properties:10"]["betterquesting:10"]
    data["repeat_time"] = props["repeatTime:3"]
    data["visibility"] = props["visibility:8"]
    data["unlocks"] = [dict(r) for r in db.execute("""
        SELECT q.id,q.title,q.quest_logic FROM quest_prerequisites p JOIN quests q ON q.id=p.quest_id
        WHERE p.prerequisite_id=? ORDER BY q.title,q.id
    """, (qid,))]
    data["completed_by"] = [dict(r) for r in db.execute("""
        SELECT q.id,q.title FROM quest_completions c JOIN quests q ON q.id=c.quest_id
        WHERE c.completed_id=? ORDER BY q.title,q.id
    """, (qid,))]
    items = [dict(r) for r in db.execute("SELECT * FROM quest_items WHERE quest_id=? ORDER BY slot", (qid,))]
    for section, key, roles in (("tasks", "taskID:8", ("task", "fluid")),
                                ("rewards", "rewardID:8", ("reward", "choice"))):
        data[section] = []
        for group in sorted(source[section + ":9"].values(), key=lambda g: g["index:3"]):
            index = group["index:3"]
            entry = {"type": group[key].split(":")[-1], "index": index,
                     "items": [i for i in items if i["group_index"] == index and i["role"] in roles]}
            # Include task flags, hunt targets, location coordinates, XP, etc.
            for name, value in group.items():
                if name not in (key, "index:3", "questID:8") and not isinstance(value, dict):
                    entry[name.rsplit(":", 1)[0]] = value
            if entry["type"] == "questcompletion":
                entry["target"] = dict(db.execute("""
                    SELECT q.id,q.title FROM quest_completions c JOIN quests q ON q.id=c.completed_id
                    WHERE c.quest_id=? AND c.reward_index=?
                """, (qid, index)).fetchone())
            data[section].append(entry)
    return data


def prerequisites(db, ref, depth=None):
    """Breadth first. Each node retains all direct edges, even at the depth limit."""
    prepare(db)
    if depth is not None and depth < 0:
        raise ValueError("depth cannot be negative")
    queue = deque([(resolve(db, ref), 0)])
    seen = set()
    rows = []
    while queue:
        qid, distance = queue.popleft()
        if qid in seen:
            continue
        seen.add(qid)
        node = summary(db, qid)
        rows.append(dict(node, depth=distance))
        if depth is None or distance < depth:
            queue.extend((parent["id"], distance + 1) for parent in node["prerequisites"])
    return rows


def add_commands(commands):
    for name, help_text in (
        ("quests", "Find quests by title, chapter or description"),
        ("rewards", "Find quests awarding an item, including choices"),
        ("tasks", "Find quests requesting an item or fluid"),
        ("quest", "Show a quest by ID or full title"),
        ("prereqs", "Follow a quest's prerequisites, listing each once"),
    ):
        cmd = commands.add_parser(name, help=help_text)
        cmd.add_argument("--json", action="store_true")
        if name in ("quest", "prereqs"):
            cmd.add_argument("ref", help="Quest ID or exact title")
            if name == "quest":
                cmd.add_argument("--raw", action="store_true", help="Print original Better Questing JSON")
            else:
                cmd.add_argument("--depth", type=int, help="Expand up to this distance from the target")
        else:
            if name == "quests":
                cmd.add_argument("term", nargs="?", default="")
                cmd.add_argument("--text", action="store_true", help="Also search quest descriptions")
            else:
                cmd.add_argument("term")
            cmd.add_argument("--chapter")
            cmd.add_argument("--exact", action="store_true")
            cmd.add_argument("--limit", type=int, default=12)
            cmd.add_argument("--offset", type=int, default=0)


def item_label(item):
    unit = " L" if item["role"] == "fluid" else "×"
    ore = f" [{item['ore_dict']}]" if item["ore_dict"] else ""
    return f"{item['quantity']}{unit} {item['name']}{ore}"


def label(row):
    return f"#{row['id']} {row['title']}"


def heading(row):
    return label(row) + ("  |  " + ", ".join(row["chapters"]) if row["chapters"] else "")


def print_detail(row):
    print(heading(row))
    parents = ", ".join(map(label, row["prerequisites"])) or "none"
    print(f"Prerequisites ({row['quest_logic']})  {parents}")
    print(f"Tasks ({row['task_logic']})")
    for task in row["tasks"]:
        flags = [task["type"]]
        if task.get("requireOnlyOneItem"):
            flags.append("any one")
        if task.get("consume"):
            flags.append("consumes")
        text = ", ".join(map(item_label, task["items"]))
        if task["type"] in ("hunt", "meeting"):
            text = f"{task.get('required', task.get('amount'))}× {task['target']}"
        elif task["type"] == "location":
            text = f"{task['name']} (dimension {task['dimension']})"
        print("  " + " / ".join(flags) + "  " + text)
    print("Rewards")
    for group in row["rewards"]:
        kind = group["type"]
        if kind == "questcompletion":
            print("  Completes  " + label(group["target"]))
        elif kind == "xp":
            print(f"  {group['amount']} " + ("levels" if group["isLevels"] else "XP"))
        else:
            print(("  Choose one  " if kind == "choice" else "  Items  ") +
                  ", ".join(map(item_label, group["items"])))
    if row["completed_by"]:
        print("Also completed by  " + ", ".join(map(label, row["completed_by"])))
    if row["unlocks"]:
        print("Prerequisite for  " + ", ".join(map(label, row["unlocks"])))
    print(row["description"])


def run(db, args):
    more = False
    if args.command == "quest":
        result = detail(db, args.ref, args.raw)
    elif args.command == "prereqs":
        result = prerequisites(db, args.ref, args.depth)
    else:
        if args.limit < 1 or args.offset < 0:
            raise ValueError("limit must be positive and offset cannot be negative")
        rows = find(db, args.term, args.command, args.chapter, args.exact,
                    getattr(args, "text", False), args.limit + 1, args.offset)
        result, more = rows[:args.limit], len(rows) > args.limit
    if args.json or getattr(args, "raw", False):
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif args.command == "quest":
        print_detail(result)
    elif args.command == "prereqs":
        for row in result:
            parents = ", ".join("#" + p["id"] for p in row["prerequisites"])
            print(f"{row['depth']:>3}  {label(row)}" +
                  (f"  <- {row['quest_logic']} {parents}" if parents else ""))
    else:
        for row in result:
            print(heading(row))
            for item in row.get("matches", []):
                print(f"  {item['role']}  {item_label(item)}")
        if not result:
            print("No matching quests.")
        if more:
            print(f"More matches available. Use --offset {args.offset + args.limit}.")
