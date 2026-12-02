"""Tests for scripts/build_recipes.py: markdown recipes in, recipes.json out.

Run with:  python3 -m unittest discover -s tests
"""

import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_recipes as b  # noqa: E402


def write(folder, name, text):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    return path


class ParseTime(unittest.TestCase):
    def test_plain_minutes(self):
        self.assertEqual(b.parse_time("25 minutes"), 25)
        self.assertEqual(b.parse_time("90"), 90)
        self.assertEqual(b.parse_time("10 min"), 10)

    def test_hours_count_as_sixty_minutes(self):
        self.assertEqual(b.parse_time("1 hour 20 minutes"), 80)
        self.assertEqual(b.parse_time("1h20"), 80)
        self.assertEqual(b.parse_time("1h 20m"), 80)
        self.assertEqual(b.parse_time("1.5 hours"), 90)
        self.assertEqual(b.parse_time("2 ore"), 120)

    def test_template_total_wins(self):
        body = "- Preparation: 10\n- Cooking: 20\n- Total: 35 minutes"
        self.assertEqual(b.parse_time(body), 35)

    def test_template_without_total_adds_the_parts(self):
        body = "- Preparation: 10 minutes\n- Cooking: 1 hour\n- Total:"
        self.assertEqual(b.parse_time(body), 70)

    def test_empty_template_has_no_time(self):
        self.assertIsNone(b.parse_time("- Preparation:\n- Cooking:\n- Total:"))
        self.assertIsNone(b.parse_time(""))


class ParseRecipe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "recipes"

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_recipe(self):
        path = write(self.dir, "dinner/frittata.md", """
            # Frittata

            Version: 1.2
            Status: Tested

            ## Summary
            Eggs and courgette.

            ## Rating
            ★★★★☆

            ## Time
            20 minutes

            ## Ingredients
            - 3 eggs
            - 1 courgette

            ## Method
            1. Beat the eggs.
            2. Cook slowly.

            ## Notes
            - Good cold.

            ## Mustard variation
            Add a spoon of Dijon.
            """)
        recipe = b.parse_recipe(path)
        self.assertEqual(recipe["id"], "frittata")
        self.assertEqual(recipe["title"], "Frittata")
        self.assertEqual(recipe["category"], "Dinner")
        self.assertEqual(recipe["icon"], b.ICON_BY_CATEGORY["Dinner"])
        self.assertEqual(recipe["status"], "Tested")
        self.assertEqual(recipe["version"], "1.2")
        self.assertEqual(recipe["time"], 20)
        self.assertEqual(recipe["rating"], 4)
        self.assertEqual(recipe["ingredients"], ["3 eggs", "1 courgette"])
        self.assertEqual(recipe["method"], ["Beat the eggs.", "Cook slowly."])
        # an unknown section is kept, appended to the notes
        self.assertIn("Good cold.", recipe["note"])
        self.assertIn("Mustard variation: Add a spoon of Dijon.", recipe["note"])

    def test_template_rating_with_emoji_stars(self):
        path = write(self.dir, "lunch/toast.md", """
            # Toast

            ## Rating
            ⭐⭐⭐☆☆
            """)
        self.assertEqual(b.parse_recipe(path)["rating"], 3)

    def test_missing_title_is_an_error(self):
        path = write(self.dir, "dinner/untitled.md", "## Summary\nNo title here.\n")
        with self.assertRaises(ValueError):
            b.parse_recipe(path)

    def test_text_is_kept_as_written(self):
        # escaping is the website's job: the JSON keeps the author's text intact
        path = write(self.dir, "dinner/odd.md", "# Salt & pepper <b>pasta</b>\n")
        self.assertEqual(b.parse_recipe(path)["title"], "Salt & pepper <b>pasta</b>")


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "recipes"
        write(self.dir, "soups/onion.md", """
            # Onion soup

            Status: Production ready

            ## Summary
            Slow onions.

            ## Time
            50 minutes

            ## Ingredients
            - 3 onions
            """)
        write(self.dir, "soups/onion.it.md", """
            # Zuppa di cipolle

            ## Summary
            Cipolle lente.

            ## Ingredients
            - 3 cipolle
            """)
        write(self.dir, "salads/tuna.md", """
            # Tuna salad

            Status: To test
            """)

    def tearDown(self):
        self.tmp.cleanup()

    def test_english_skips_translations_and_sorts_by_status(self):
        recipes = json.loads(b.build("en", self.dir))["recipes"]
        self.assertEqual([r["id"] for r in recipes], ["onion", "tuna"])
        self.assertEqual(recipes[0]["title"], "Onion soup")

    def test_italian_takes_content_from_the_translation(self):
        recipes = {r["id"]: r for r in json.loads(b.build("it", self.dir))["recipes"]}
        onion = recipes["onion"]
        self.assertTrue(onion["translated"])
        self.assertEqual(onion["title"], "Zuppa di cipolle")
        self.assertEqual(onion["ingredients"], ["3 cipolle"])
        self.assertEqual(onion["category"], "Zuppa")
        # metadata stays anchored to the English recipe
        self.assertEqual(onion["time"], 50)
        self.assertEqual(onion["status"], "Production ready")
        self.assertFalse(recipes["tuna"]["translated"])
        self.assertEqual(recipes["tuna"]["title"], "Tuna salad")


class RepositoryRecipes(unittest.TestCase):
    def test_every_recipe_in_the_repo_parses_with_a_time(self):
        for recipe in json.loads(b.build("en"))["recipes"]:
            with self.subTest(recipe=recipe["id"]):
                self.assertTrue(recipe["title"])
                self.assertIsInstance(recipe["time"], int)


if __name__ == "__main__":
    unittest.main()
