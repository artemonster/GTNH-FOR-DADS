"""Regression checks for the bundled GTNH 2.9.3 snapshot. Run python -m unittest."""

import json
import subprocess
import sys
import unittest

import recipes


def cli(*args):
    return json.loads(subprocess.check_output(
        [sys.executable, "-B", recipes.__file__, *args, "--json"]
    ))


class RecipeTests(unittest.TestCase):
    def test_conversion_and_aliases(self):
        opts = dict(machine="gt.recipe.electrolyzer", max_eut=128, exact=True)
        expected = [recipes.get_recipe(240949)]
        self.assertEqual(recipes.get_recipes("Nitrogen", ingredient="Saltpeter Dust", **opts), expected)
        self.assertEqual(recipes.get_usage("Saltpeter Dust", product="Nitrogen", **opts), expected)
        flags = ["--machine", "gt.recipe.electrolyzer", "--max-eut", "128", "--exact"]
        self.assertEqual(cli("get-recipes", "Nitrogen", "--input", "Saltpeter Dust", *flags), expected)
        self.assertEqual(cli("get-usage", "Saltpeter Dust", "--output", "Nitrogen", *flags), expected)
        self.assertEqual(cli("show", "240949"), expected)
        self.assertIsNone(recipes.get_recipe(-1))

    def test_material_identity(self):
        names = {m["name"] for m in recipes.find_materials("alum oreberry")}
        self.assertTrue({"Aluminium Oreberry Seeds", "Aluminum Oreberry"} <= names)
        self.assertEqual(recipes.get_usage("TConstruct:oreBerries:4", machine="macerator",
                                           exact=True), [recipes.get_recipe(163559)])

    def test_unrated_and_alternatives(self):
        opts = dict(product="Drawer Controller", exact=True, max_eut=128)
        self.assertEqual(recipes.get_usage("Oak Drawers 2x2", **opts), [])
        opts["include_unrated"] = True
        self.assertEqual(recipes.get_usage("Oak Drawers 2x2", **opts), [recipes.get_recipe(16570)])
        self.assertEqual(recipes.get_usage("Oak Drawers 2x2", primary_only=True, **opts), [])

    def test_pagination_and_validation(self):
        rows = recipes.find_recipes(machine="assembler", limit=3)
        self.assertEqual(cli("machine", "assembler", "--limit", "2", "--offset", "1"), rows[1:])
        for invalid in (dict(limit=0), dict(offset=-1), dict(max_eut=-1),
                        dict(include_unrated=True), dict(ingredient=" ")):
            with self.assertRaises(ValueError):
                recipes.find_recipes(**invalid)

    def test_crops(self):
        pool, = cli("cross", "Allium", "Pink Tulip")
        self.assertEqual((pool["id"], len(pool["ingredients"]), pool["results"]), (86760, 26, []))
        self.assertEqual(recipes.get_crosses("Allium Seeds", "cropsnh:pinkTulip"), [pool])
        self.assertIn(86715, [r["id"] for r in recipes.get_crosses("Dandelion", "Dandelion")])
        self.assertEqual(recipes.get_crosses("Nether Stone Lily", "Wheat")[0]["id"], 85956)
        with self.assertRaises(ValueError):
            recipes.get_crosses("Allium", "unknown crop")


class QuestTests(unittest.TestCase):
    def test_drawer_reward_and_tasks(self):
        result, = cli("rewards", "Drawer Controller", "--exact")
        self.assertEqual(result["id"], "1635")
        self.assertEqual(result["chapters"], ["Basic Automation"])
        self.assertEqual(result["matches"][0]["role"], "reward")
        self.assertEqual(recipes.get_rewards("StorageDrawers:controller:0", exact=True), [result])
        quest = recipes.get_quest("Simple Storage System")
        self.assertEqual(quest, cli("quest", "1635"))
        task, = quest["tasks"]
        self.assertEqual(task["consume"], 0)
        self.assertIn(("Oak Drawers 2x2", 16), [(s["name"], s["quantity"]) for s in task["items"]])
        self.assertNotIn("1635", [q["id"] for q in recipes.get_tasks("Drawer Controller")])

    def test_graph(self):
        rows = recipes.get_prerequisites(1635, depth=5)
        self.assertEqual(rows, cli("prereqs", "1635", "--depth", "5"))
        self.assertEqual([q["id"] for q in rows].count("1626"), 1)
        self.assertEqual(max(q["depth"] for q in rows), 5)
        branch = next(q for q in rows if q["id"] == "1630")
        self.assertEqual(branch["quest_logic"], "AND")
        self.assertEqual({q["id"] for q in branch["prerequisites"]}, {"1627", "1628"})
        self.assertEqual(recipes.get_quest(178)["quest_logic"], "OR")
        self.assertEqual(recipes.get_quest(3031)["quest_logic"], "XOR")
        self.assertIn("1164", [q["id"] for q in recipes.get_quest(94)["completed_by"]])

    def test_choices_and_raw(self):
        rows = recipes.get_rewards("LootBag (Agriculturalist)", exact=True, limit=100)
        match = next(q for q in rows if q["id"] == "1542")
        self.assertEqual(match["matches"][0]["role"], "choice")
        raw = recipes.get_quest(1542, raw=True)
        self.assertEqual(raw["questIDLow:4"], 1542)
        self.assertIn("choices:9", raw["rewards:9"]["0:10"])
        self.assertIn("optional_retrieval", [g["type"] for g in recipes.get_quest(1542)["tasks"]])

    def test_seed_variants_and_titles(self):
        row, = recipes.get_tasks("Aluminium Oreberry Seeds", exact=True)
        self.assertEqual(row["title"], "Aluminium Berries")
        self.assertEqual(recipes.get_quest(row["id"])["title"], row["title"])
        self.assertEqual(recipes.find_quests("Simple Storage", chapter="Basic Automation")[0]["id"], "1635")
        self.assertTrue(all("ae2" in r["title"].lower() for r in recipes.find_quests("AE2")))
        with self.assertRaisesRegex(ValueError, "Multiple quests"):
            recipes.get_quest("AE Spatial Storage")
        with self.assertRaisesRegex(ValueError, "No quest"):
            recipes.get_quest("no-such-quest")


if __name__ == "__main__":
    unittest.main()
