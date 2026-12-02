#!/usr/bin/env python3
"""
Build docs/recipes.json from the markdown recipes in recipes/**.

The markdown files are the single source of truth. The website loads the
generated JSON, so adding a recipe = adding one markdown file.

Recognised structure (all sections optional except title):

    # Recipe Title

    Version: 1.1
    Status: Production ready
    Icon: 🍳            (optional override; default comes from the category)
    Category: Dinner    (optional override; default comes from the folder name)

    ## Summary
    One or two lines shown on the recipe card.

    ## Rating
    ★★★★★

    ## Time
    25 minutes

    ## Ingredients
    - 3 eggs

    ## Method
    1. Do the thing.

    ## Notes
    - Good hot or cold.

Any unrecognised H2 section (e.g. "## English mustard variation") is
appended to the notes so nothing written by a human is silently dropped.

Usage:
    python3 scripts/build_recipes.py            # writes docs/recipes.json
    python3 scripts/build_recipes.py --check    # exits non-zero if json is stale
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECIPES_DIR = ROOT / "recipes"
OUTPUT = ROOT / "docs" / "recipes.json"
OUTPUT_IT = ROOT / "docs" / "it" / "recipes.json"
CHANGELOG = ROOT / "CHANGELOG.md"
VERSION_JS = ROOT / "docs" / "version.js"

CATEGORY_BY_FOLDER = {
    "fish": "Fish",
    "dinner": "Dinner",
    "couscous": "Couscous",
    "vegetarian": "Vegetarian",
    "salads": "Salad",
    "sauces": "Sauce",
    "breakfast": "Breakfast",
    "soups": "Soup",
    "lunch": "Lunch",
}

ICON_BY_CATEGORY = {
    "Fish": "🐟",
    "Dinner": "🍳",
    "Couscous": "🥣",
    "Vegetarian": "🌱",
    "Salad": "🥗",
    "Sauce": "🍋",
    "Breakfast": "🥐",
    "Soup": "🍲",
    "Lunch": "🥪",
}

STATUS_ORDER = {"Production ready": 0, "Tested": 1, "To test": 2}


def parse_sections(text):
    """Split markdown into (preamble, {heading: body}) keeping section order."""
    parts = re.split(r"^## +(.+)$", text, flags=re.MULTILINE)
    preamble = parts[0]
    sections = {}
    for heading, body in zip(parts[1::2], parts[2::2]):
        sections[heading.strip()] = body.strip()
    return preamble, sections


def list_items(body):
    """Extract '-' or numbered list items from a section body."""
    items = []
    for line in body.splitlines():
        line = line.strip()
        m = re.match(r"^(?:[-*]|\d+\.)\s+(.*)$", line)
        if m:
            items.append(m.group(1).strip())
    return items


HOURS = r"(\d+(?:[.,]\d+)?)\s*(?:h|hr|hrs|hours?|ore|ora)(?![a-z])"
MINUTES = r"(\d+)\s*(?:m|min|mins|minutes?|minut[io])(?![a-z])"
TOTAL = re.compile(r"^\W*(?:total|totale)\b", re.IGNORECASE)
PARTS = re.compile(r"^\W*(?:prep|preparation|preparazione|cook|cooking|cottura)\b", re.IGNORECASE)


def minutes_in(text):
    """Minutes in a phrase such as "25 minutes", "1 hour 20 minutes", "1h20" or "90"."""
    hours = sum(float(h.replace(",", ".")) for h in re.findall(HOURS, text, re.IGNORECASE))
    minutes = sum(int(m) for m in re.findall(MINUTES, text, re.IGNORECASE))
    if not hours and not minutes:
        bare = re.search(r"\d+", text)
        return int(bare.group()) if bare else None
    if hours and not minutes:
        # "1h20": the minutes after an hour carry no unit
        trailing = re.search(r"(?:h|hr|hrs|hours?|ore|ora)\s*(\d+)\s*$", text, re.IGNORECASE)
        minutes = int(trailing.group(1)) if trailing else 0
    return round(hours * 60 + minutes)


def parse_time(body):
    """Total minutes from a ## Time section.

    The template lists Preparation, Cooking and Total: Total wins when it is
    filled in, otherwise preparation and cooking are added up; a section with
    no such labels ("25 minutes") is read as a whole.
    """
    lines = [line for line in body.splitlines() if re.search(r"\d", line)]
    totals = [line for line in lines if TOTAL.match(line)]
    if totals:
        return minutes_in(totals[0].split(":", 1)[-1])
    parts = [line for line in lines if PARTS.match(line)]
    if parts:
        found = [minutes_in(line.split(":", 1)[-1]) for line in parts]
        return sum(m for m in found if m) or None
    return minutes_in(body) if lines else None


def parse_recipe(path):
    text = path.read_text(encoding="utf-8")
    preamble, sections = parse_sections(text)

    title_match = re.search(r"^# +(.+)$", preamble, flags=re.MULTILINE)
    if not title_match:
        raise ValueError(f"{path}: missing H1 title")
    title = title_match.group(1).strip()

    def field(name, default=""):
        m = re.search(rf"^{name}:\s*(.+?)\s*$", preamble, flags=re.MULTILINE)
        return m.group(1).strip() if m else default

    folder = path.parent.name
    category = field("Category") or CATEGORY_BY_FOLDER.get(folder, folder.capitalize())
    icon = field("Icon") or ICON_BY_CATEGORY.get(category, "🍽️")

    time_minutes = parse_time(sections.get("Time", ""))

    # The template writes the rating with ⭐ (filled) and ☆ (empty); older recipes use ★.
    rating_text = sections.get("Rating", "")
    rating = (rating_text.count("★") + rating_text.count("⭐")) or None

    known = {"Summary", "Rating", "Time", "Ingredients", "Method", "Notes"}
    notes = list_items(sections.get("Notes", "")) or (
        [sections["Notes"]] if sections.get("Notes") else []
    )
    for heading, body in sections.items():
        if heading not in known:
            notes.append(f"{heading}: {body}")

    return {
        "id": path.stem,
        "title": title,
        "category": category,
        "status": field("Status", "To test"),
        "version": field("Version", "1.0"),
        "time": time_minutes,
        "icon": icon,
        "summary": sections.get("Summary", ""),
        "rating": rating,
        "ingredients": list_items(sections.get("Ingredients", "")),
        "method": list_items(sections.get("Method", "")),
        "note": " ".join(notes),
        "source": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
    }


CATEGORY_IT = {
    "Fish": "Pesce",
    "Dinner": "Cena",
    "Couscous": "Couscous",
    "Vegetarian": "Vegetariano",
    "Salad": "Insalata",
    "Sauce": "Salsa",
    "Breakfast": "Colazione",
    "Soup": "Zuppa",
    "Lunch": "Pranzo",
}


def build(lang="en", recipes_dir=None):
    recipes_dir = recipes_dir or RECIPES_DIR
    paths = sorted(p for p in recipes_dir.glob("**/*.md") if not p.name.endswith(".it.md"))
    recipes = []
    for path in paths:
        recipe = parse_recipe(path)
        if lang == "it":
            recipe["category"] = CATEGORY_IT.get(recipe["category"], recipe["category"])
            it_path = path.with_name(path.stem + ".it.md")
            if it_path.exists():
                # Content (title, summary, ingredients, method, notes) from the
                # translation; metadata (id, version, status, time, icon, rating)
                # stays anchored to the English base so the two never drift.
                translated = parse_recipe(it_path)
                for field in ("title", "summary", "ingredients", "method", "note"):
                    if translated[field]:
                        recipe[field] = translated[field]
                recipe["translated"] = True
            else:
                recipe["translated"] = False  # falls back to English content
        recipes.append(recipe)
    recipes.sort(key=lambda r: (STATUS_ORDER.get(r["status"], 9), r["title"]))
    return json.dumps({"recipes": recipes}, indent=2, ensure_ascii=False) + "\n"


def site_version():
    """Read the current site version from the top entry of CHANGELOG.md.

    Returns None when there is no changelog (e.g. an image built without
    it), so the caller keeps the existing version.js instead of crashing.
    """
    if not CHANGELOG.exists():
        return None
    m = re.search(r"^## +(\d+\.\d+\.\d+)", CHANGELOG.read_text(encoding="utf-8"), re.MULTILINE)
    return m.group(1) if m else "0.0.0"


def build_version_js():
    version = site_version()
    if version is None:
        return None
    return (
        "// Generated from CHANGELOG.md by scripts/build_recipes.py - do not edit.\n"
        f'window.WELLEATING_VERSION = "{version}";\n'
        "document.addEventListener(\"DOMContentLoaded\", () => {\n"
        "  document.querySelectorAll(\"[data-version]\").forEach(el => {\n"
        "    el.textContent = \"v\" + window.WELLEATING_VERSION;\n"
        "  });\n"
        "});\n"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="verify docs/recipes.json is up to date")
    parser.add_argument("--source", type=Path, default=None,
                        help="recipes directory to read (default: <repo>/recipes)")
    parser.add_argument("--output-dir", type=Path, default=None,
                        help="write recipes.json and it/recipes.json under this directory (default: <repo>/docs)")
    args = parser.parse_args()

    out_en = (args.output_dir / "recipes.json") if args.output_dir else OUTPUT
    out_it = (args.output_dir / "it" / "recipes.json") if args.output_dir else OUTPUT_IT
    outputs = {
        out_en: build("en", args.source),
        out_it: build("it", args.source),
    }
    version_js = build_version_js()
    if version_js is not None:
        outputs[(args.output_dir / "version.js") if args.output_dir else VERSION_JS] = version_js
    else:
        print("CHANGELOG.md not found: keeping the existing version.js.")

    if args.check:
        stale = [path for path, generated in outputs.items()
                 if (path.read_text(encoding="utf-8") if path.exists() else "") != generated]
        if stale:
            names = ", ".join(str(p.relative_to(ROOT)) for p in stale)
            print(f"Stale: {names}. Run: python3 scripts/build_recipes.py")
            sys.exit(1)
        print("recipes.json files are up to date.")
        return

    for path, generated in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(generated, encoding="utf-8")
        shown = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        if path.suffix == ".json":
            print(f"Wrote {shown} with {generated.count(chr(34) + 'id' + chr(34) + ':')} recipes.")
        else:
            print(f"Wrote {shown}.")


if __name__ == "__main__":
    main()
