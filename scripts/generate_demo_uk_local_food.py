#!/usr/bin/env python3
"""
Generate plausible but non-genuine UK local food demo data.

Produces:
  fixtures/demo_uk_local_food/*.jsonld  — DFC v2.0.0 JSON-LD graphs (primary)
  fixtures/demo_uk_local_food/csv/*.csv — Derived CSVs importable via djangoldp_csv
  fixtures/demo_uk_local_food/images/logos/*.svg — CC0 farm logos (dfc-b:logo)
  fixtures/demo_uk_local_food/images/products/*.svg — CC0 product promo images (dfc-b:Image)
  fixtures/demo_uk_local_food/images_manifest.json — image inventory + licenses
  fixtures/demo_uk_local_food/ATTRIBUTION.json — photorealism attribution (empty in placeholder mode)

Deterministic with --seed (default 42). Stdlib only, no faker dependency.

10 fictional producers × ~4 SuppliedProducts each (~40) + Addresses,
CatalogItems, CustomerCategories, Offers, Prices.

All names/addresses are invented. Postcodes are plausible but not tied to
real businesses. Do not use for deliveries.
Images are local CC0 SVG placeholders (or, with --images-mode wikimedia,
external CC-BY Wikimedia URLs with attribution) — see --help.

Usage:
  python scripts/generate_demo_uk_local_food.py
  python scripts/generate_demo_uk_local_food.py --seed 42 --producers 10
  python scripts/generate_demo_uk_local_food.py --images-mode placeholder
  python scripts/generate_demo_uk_local_food.py --images-mode wikimedia --seed 42
  # Absolute hosted URLs (e.g. for a demo site that doesn't serve the repo tree):
  python scripts/generate_demo_uk_local_food.py --images-base-url https://cdn.jsdelivr.net/gh/<org>/<repo>@<sha>/fixtures/demo_uk_local_food
"""

import argparse
import csv
import html
import hashlib
import json
import random
import re
from pathlib import Path

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CONTEXT_V2 = "https://w3id.org/dfc/ontology/context/context_2.0.0.json"

BASE_IRI = "http://example.org/api/dfc"  # matches fixtures/* in spec
CSV_BASE = "https://demo.fooddatacollaboration.org.uk/api/dfc"

# UK-ish locations — cities/counties/postcode areas are real, combos are invented
LOCATIONS = [
    {"city": "Bristol", "region": "Somerset", "postcode_area": "BS", "lat": 51.45, "lon": -2.58},
    {"city": "Bath", "region": "Somerset", "postcode_area": "BA", "lat": 51.38, "lon": -2.36},
    {"city": "Totnes", "region": "Devon", "postcode_area": "TQ", "lat": 50.43, "lon": -3.68},
    {"city": "Stroud", "region": "Gloucestershire", "postcode_area": "GL", "lat": 51.74, "lon": -2.21},
    {"city": "Frome", "region": "Somerset", "postcode_area": "BA", "lat": 51.23, "lon": -2.32},
    {"city": "Canterbury", "region": "Kent", "postcode_area": "CT", "lat": 51.28, "lon": 1.08},
    {"city": "Norwich", "region": "Norfolk", "postcode_area": "NR", "lat": 52.63, "lon": 1.29},
    {"city": "Truro", "region": "Cornwall", "postcode_area": "TR", "lat": 50.26, "lon": -5.05},
    {"city": "York", "region": "North Yorkshire", "postcode_area": "YO", "lat": 53.96, "lon": -1.08},
    {"city": "Hereford", "region": "Herefordshire", "postcode_area": "HR", "lat": 52.06, "lon": -2.72},
    {"city": "Lewes", "region": "East Sussex", "postcode_area": "BN", "lat": 50.87, "lon": 0.01},
    {"city": "Hexham", "region": "Northumberland", "postcode_area": "NE", "lat": 54.97, "lon": -2.10},
]

PRODUCER_TEMPLATES = [
    ("Bramble Hill", "Market Garden"),
    ("Wye Valley", "Pastures"),
    ("Moorland Field", "Farm"),
    ("Cotswold Edge", "Dairy"),
    ("Blackdown Hills", "Orchard"),
    ("Severn Vale", "Growers"),
    ("Tamar Valley", "Smallholding"),
    ("Vale of York", "Heritage Farm"),
    ("Weald & Down", "Organics"),
    ("Northumbrian Moor", "Free Range"),
    ("Somerset Levels", "Collective"),
    ("Cornish Hedgerow", "Produce"),
]

STREETS = [
    "Farm Lane", "High Street", "Mill Lane", "Orchard Way",
    "Church Lane", "Green Lane", "Hollow Lane", "Barn Close",
    "The Green", "Station Road", "Old Orchard", "Meadow View",
]

CONTACT_FIRST = ["Aisha", "Tom", "Maya", "Huw", "Grace", "Owen", "Priya", "Sam", "Lena", "Jon", "Ffion", "Callum"]
CONTACT_LAST = ["Morgan", "Patel", "Hughes", "O'Leary", "Evans", "Khan", "Williams", "Davies", "Ahmed", "Brown"]

# Product pool — name, DFC product type slug, unit, price range (min, max GBP), quantity
PRODUCT_POOL = [
    ("Seasonal Veg Box - Small", "vegetable", "dfc-m:Piece", (11.5, 15.0), "1 box"),
    ("Carrots - Washed", "carrot", "dfc-m:Kilogram", (1.6, 2.4), "1 kg"),
    ("Potatoes - Maris Piper", "potato", "dfc-m:Kilogram", (1.4, 2.2), "1 kg"),
    ("Onions - Brown", "onion", "dfc-m:Kilogram", (1.8, 2.6), "1 kg"),
    ("Leeks - Trimmed", "leek", "dfc-m:Kilogram", (2.2, 3.5), "500 g"),
    ("Kale - Curly", "kale", "dfc-m:Gram", (1.8, 2.8), "200 g"),
    ("Spinach - Baby Leaf", "spinach", "dfc-m:Gram", (2.0, 3.0), "150 g"),
    ("Beetroot - Bunch", "beetroot", "dfc-m:Piece", (1.5, 2.5), "bunch"),
    ("Strawberries", "strawberry", "dfc-m:Gram", (3.0, 4.5), "250 g"),
    ("Raspberries", "raspberry", "dfc-m:Gram", (2.8, 4.2), "200 g"),
    ("Apples - Mixed Heritage", "apples", "dfc-m:Kilogram", (2.5, 4.0), "1 kg"),
    ("Pears - Conference", "pear", "dfc-m:Kilogram", (2.4, 3.8), "1 kg"),
    ("Plums - Victoria", "plum", "dfc-m:Kilogram", (3.0, 5.0), "500 g"),
    ("Free Range Eggs (6)", "egg", "dfc-m:Piece", (2.2, 3.4), "6 eggs"),
    ("Free Range Eggs (12)", "egg", "dfc-m:Piece", (3.8, 5.5), "12 eggs"),
    ("Whole Milk", "milk", "dfc-m:Litre", (1.1, 1.6), "1 L"),
    ("Butter - Salted Block", "butter", "dfc-m:Gram", (2.4, 3.6), "250 g"),
    ("Mature Cheddar (Cow)", "mature-cheese", "dfc-m:Gram", (3.5, 5.5), "250 g"),
    ("Fresh Goats Cheese", "goat-fresh-cheese", "dfc-m:Gram", (2.8, 4.5), "150 g"),
    ("Sourdough Loaf", "bread", "dfc-m:Piece", (3.2, 5.0), "1 loaf"),
    ("Rye Bread", "bread", "dfc-m:Piece", (3.0, 4.8), "1 loaf"),
    ("Raw Wildflower Honey", "honey", "dfc-m:Gram", (4.5, 7.5), "340 g"),
    ("Heritage Tomatoes", "tomato", "dfc-m:Gram", (2.6, 4.0), "500 g"),
    ("Courgettes", "courgette", "dfc-m:Kilogram", (2.0, 3.2), "500 g"),
    ("Cucumber", "cucumber", "dfc-m:Piece", (0.9, 1.6), "1 piece"),
    ("Lamb - Leg Joint", "lamb", "dfc-m:Kilogram", (14.0, 18.5), "1 kg"),
    ("Beef - Topside", "beef", "dfc-m:Kilogram", (16.0, 20.0), "1 kg"),
    ("Pork - Shoulder", "pork", "dfc-m:Kilogram", (9.0, 13.0), "1 kg"),
    ("Chicken - Whole", "chicken", "dfc-m:Kilogram", (7.5, 11.0), "1.5 kg"),
    ("Basil Pesto - 100g", "processed-vegetable", "dfc-m:Gram", (3.5, 5.2), "100 g"),
    ("Apple Juice - Cloudy", "fruit-juice", "dfc-m:Litre", (2.8, 4.2), "1 L"),
    ("Jam - Strawberry", "jam", "dfc-m:Gram", (3.2, 5.0), "340 g"),
]

DFC_PT_PREFIX = "https://github.com/datafoodconsortium/taxonomies/releases/latest/download/productTypes.rdf#"
DFC_M_PREFIX = "dfc-m:"

POSTCODE_RE = re.compile(r"^[A-Z]{1,2}[0-9][0-9A-Z]?\s[0-9][A-Z]{2}$")

# ---------------------------------------------------------------------------
# Image constants — local CC0 placeholders + wikimedia photorealism stub
# ---------------------------------------------------------------------------

# One icon per dfc-pt slug — used for placeholder SVG generation (deterministic, stdlib only)
PRODUCT_ICON_MAP: dict[str, dict] = {
    "vegetable": {"shape": "crate", "bg": "#e8f5e9", "fg": "#2e7d32", "glyph": "▦"},
    "carrot": {"shape": "carrot", "bg": "#fff3e0", "fg": "#e65100", "glyph": "🥕"},
    "potato": {"shape": "oval", "bg": "#efebe9", "fg": "#4e342e", "glyph": "●"},
    "onion": {"shape": "onion", "bg": "#fce4ec", "fg": "#ad1457", "glyph": "◯"},
    "leek": {"shape": "stalk", "bg": "#e8f5e9", "fg": "#33691e", "glyph": "┃"},
    "kale": {"shape": "leaf", "bg": "#e8f5e9", "fg": "#1b5e20", "glyph": "🍃"},
    "spinach": {"shape": "leaf", "bg": "#e8f5e9", "fg": "#2e7d32", "glyph": "♣"},
    "beetroot": {"shape": "circle", "bg": "#fce4ec", "fg": "#880e4f", "glyph": "⬤"},
    "strawberry": {"shape": "berry", "bg": "#ffebee", "fg": "#c62828", "glyph": "♥"},
    "raspberry": {"shape": "berry", "bg": "#fce4ec", "fg": "#ad1457", "glyph": "♦"},
    "apples": {"shape": "apple", "bg": "#ffebee", "fg": "#b71c1c", "glyph": "🍎"},
    "pear": {"shape": "pear", "bg": "#f1f8e9", "fg": "#558b2f", "glyph": "🍐"},
    "plum": {"shape": "plum", "bg": "#f3e5f5", "fg": "#6a1b9a", "glyph": "⬤"},
    "egg": {"shape": "egg", "bg": "#fffde7", "fg": "#f57f17", "glyph": "⬭"},
    "milk": {"shape": "bottle", "bg": "#e3f2fd", "fg": "#1565c0", "glyph": "▯"},
    "butter": {"shape": "block", "bg": "#fffde7", "fg": "#f9a825", "glyph": "▬"},
    "mature-cheese": {"shape": "wedge", "bg": "#fff8e1", "fg": "#ff8f00", "glyph": "◣"},
    "goat-fresh-cheese": {"shape": "wedge", "bg": "#fafafa", "fg": "#616161", "glyph": "◣"},
    "bread": {"shape": "loaf", "bg": "#efebe9", "fg": "#6d4c41", "glyph": "▭"},
    "honey": {"shape": "jar", "bg": "#fff8e1", "fg": "#f57f17", "glyph": "⬢"},
    "tomato": {"shape": "tomato", "bg": "#ffebee", "fg": "#c62828", "glyph": "●"},
    "courgette": {"shape": "courgette", "bg": "#e8f5e9", "fg": "#33691e", "glyph": "▬"},
    "cucumber": {"shape": "cucumber", "bg": "#e8f5e9", "fg": "#2e7d32", "glyph": "▬"},
    "lamb": {"shape": "cut", "bg": "#ffebee", "fg": "#b71c1c", "glyph": "⬔"},
    "beef": {"shape": "cut", "bg": "#ffebee", "fg": "#880e4f", "glyph": "⬔"},
    "pork": {"shape": "cut", "bg": "#fce4ec", "fg": "#c62828", "glyph": "⬔"},
    "chicken": {"shape": "drumstick", "bg": "#fff3e0", "fg": "#e65100", "glyph": "♪"},
    "processed-vegetable": {"shape": "jar", "bg": "#e8f5e9", "fg": "#558b2f", "glyph": "⬢"},
    "fruit-juice": {"shape": "bottle", "bg": "#fff3e0", "fg": "#ef6c00", "glyph": "▯"},
    "jam": {"shape": "jar", "bg": "#fce4ec", "fg": "#c62828", "glyph": "⬢"},
}

# Photorealism stub: mapping dfc-pt slug → Wikimedia Commons CC-BY/CC-BY-SA image
# These are representative examples; real deployment should verify each URL+license
# with commons.wikimedia.org and copy author/license into ATTRIBUTION.json.
# For now, mode=wikimedia will use these URLs instead of local SVGs (with attribution).
WIKIMEDIA_IMAGES: dict[str, dict] = {
    "apples": {"url": "https://upload.wikimedia.org/wikipedia/commons/1/15/Red_Apple.jpg", "author": "Abhijit Tembhekar from Mumbai, India", "license": "CC BY 2.0", "source": "https://commons.wikimedia.org/wiki/File%3ARed_Apple.jpg"},
    "beef": {"url": "https://upload.wikimedia.org/wikipedia/commons/6/60/Standing-rib-roast.jpg", "author": "Michael C. Berch, aka MCB at en.wikipedia", "license": "CC BY-SA 2.5", "source": "https://commons.wikimedia.org/wiki/File%3AStanding-rib-roast.jpg"},
    "beetroot": {"url": "https://upload.wikimedia.org/wikipedia/commons/2/21/Beets-Bundle.jpg", "author": "Evan-Amos", "license": "CC0", "source": "https://commons.wikimedia.org/wiki/File%3ABeets-Bundle.jpg"},
    "bread": {"url": "https://upload.wikimedia.org/wikipedia/commons/3/3b/Home_made_sour_dough_bread.jpg", "author": "Tomascastelazo", "license": "CC BY-SA 4.0", "source": "https://commons.wikimedia.org/wiki/File%3AHome_made_sour_dough_bread.jpg"},
    "butter": {"url": "https://upload.wikimedia.org/wikipedia/commons/4/48/Block_of_butter_20200928_080207.jpg", "author": "Salicyna", "license": "CC BY-SA 4.0", "source": "https://commons.wikimedia.org/wiki/File%3ABlock_of_butter_20200928_080207.jpg"},
    "carrot": {"url": "https://upload.wikimedia.org/wikipedia/commons/3/32/Carrots_of_many_colors.jpg", "author": "Stephen Ausmus", "license": "Public domain", "source": "https://commons.wikimedia.org/wiki/File%3ACarrots_of_many_colors.jpg"},
    "chicken": {"url": "https://upload.wikimedia.org/wikipedia/commons/9/9f/Ayam_kampung_free_range_chicken_meat_Indonesia.JPG", "author": "Sakurai Midori", "license": "CC BY 3.0", "source": "https://commons.wikimedia.org/wiki/File%3AAyam_kampung_free_range_chicken_meat_Indonesia.JPG"},
    "courgette": {"url": "https://upload.wikimedia.org/wikipedia/commons/d/dd/TwinZucchini.jpg", "author": "Jonathunder", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3ATwinZucchini.jpg"},
    "cucumber": {"url": "https://upload.wikimedia.org/wikipedia/commons/8/86/Cucumber_in_jaffna.JPG", "author": "Maathavan", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3ACucumber_in_jaffna.JPG"},
    "egg": {"url": "https://upload.wikimedia.org/wikipedia/commons/7/75/FreeRangeEgg.jpg", "author": "Unknown (Wikimedia Commons)", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3AFreeRangeEgg.jpg"},
    "fruit-juice": {"url": "https://upload.wikimedia.org/wikipedia/commons/2/23/Apple_juice_with_3apples.jpg", "author": "Flunse (Patrick Geltinger)", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3AApple_juice_with_3apples.jpg"},
    "goat-fresh-cheese": {"url": "https://upload.wikimedia.org/wikipedia/commons/9/9e/Crottin_02.jpg", "author": "Coyau", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3ACrottin_02.jpg"},
    "honey": {"url": "https://upload.wikimedia.org/wikipedia/commons/2/24/Three_French_monofloral_honey_jars.jpg", "author": "Hayden Soloviev", "license": "CC BY 4.0", "source": "https://commons.wikimedia.org/wiki/File%3AThree_French_monofloral_honey_jars.jpg"},
    "jam": {"url": "https://upload.wikimedia.org/wikipedia/commons/d/d0/Strawberry_jam_on_a_dish.JPG", "author": "Patr\u00edciaR", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3AStrawberry_jam_on_a_dish.JPG"},
    "kale": {"url": "https://upload.wikimedia.org/wikipedia/commons/2/27/CSA-Red-Russian-Kale.jpg", "author": "Evan-Amos", "license": "Public domain", "source": "https://commons.wikimedia.org/wiki/File:CSA-Red-Russian-Kale.jpg", "note": "File description reads \"rhubarb\" (likely copy-paste error); filename and donor series indicate Red Russian Kale."},
    "lamb": {"url": "https://upload.wikimedia.org/wikipedia/commons/d/d6/Lamb_meat.jpg", "author": "Pujanak", "license": "Public domain", "source": "https://commons.wikimedia.org/wiki/File%3ALamb_meat.jpg"},
    "leek": {"url": "https://upload.wikimedia.org/wikipedia/commons/7/7d/Prei_winter_Farinto_geoogst.jpg", "author": "Rasbak", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File:Prei_winter_Farinto_geoogst.jpg"},
    "mature-cheese": {"url": "https://upload.wikimedia.org/wikipedia/commons/1/18/Somerset-Cheddar.jpg", "author": "J.P.Lon", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3ASomerset-Cheddar.jpg"},
    "milk": {"url": "https://upload.wikimedia.org/wikipedia/commons/0/01/Milk-bottle.jpg", "author": "FiveRings (talk)", "license": "CC BY 3.0", "source": "https://commons.wikimedia.org/wiki/File%3AMilk-bottle.jpg"},
    "onion": {"url": "https://upload.wikimedia.org/wikipedia/commons/a/a2/Mixed_onions.jpg", "author": "Colin", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3AMixed_onions.jpg"},
    "pear": {"url": "https://upload.wikimedia.org/wikipedia/commons/9/99/Four_pears.jpg", "author": "Rhododendrites", "license": "CC BY-SA 4.0", "source": "https://commons.wikimedia.org/wiki/File%3AFour_pears.jpg"},
    "plum": {"url": "https://upload.wikimedia.org/wikipedia/commons/2/24/Red-Plums.jpg", "author": "Evan-Amos", "license": "CC0", "source": "https://commons.wikimedia.org/wiki/File%3ARed-Plums.jpg"},
    "pork": {"url": "https://upload.wikimedia.org/wikipedia/commons/d/df/Tomahawk_Pork_Chop_from_Netherlands.jpg", "author": "Peachyeung316", "license": "CC BY-SA 4.0", "source": "https://commons.wikimedia.org/wiki/File%3ATomahawk_Pork_Chop_from_Netherlands.jpg"},
    "potato": {"url": "https://upload.wikimedia.org/wikipedia/commons/5/5f/Potato_harvest_-_geograph.org.uk_-_1537967.jpg", "author": "Richard Webb", "license": "CC BY-SA 2.0", "source": "https://commons.wikimedia.org/wiki/File%3APotato_harvest_-_geograph.org.uk_-_1537967.jpg"},
    "processed-vegetable": {"url": "https://upload.wikimedia.org/wikipedia/commons/c/c9/BasilPesto.JPG", "author": "\u2c6e", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3ABasilPesto.JPG"},
    "raspberry": {"url": "https://upload.wikimedia.org/wikipedia/commons/a/a2/Raspberries_%28Rubus_Idaeus%29.jpg", "author": "Juhanson", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3ARaspberries_%28Rubus_Idaeus%29.jpg"},
    "spinach": {"url": "https://upload.wikimedia.org/wikipedia/commons/7/77/Spinacia_oleracea_bd-1.jpg", "author": "Kayser Ahmad", "license": "CC BY-SA 4.0", "source": "https://commons.wikimedia.org/wiki/File%3ASpinacia_oleracea_bd-1.jpg"},
    "strawberry": {"url": "https://upload.wikimedia.org/wikipedia/commons/d/de/FraiseFruitPhoto.jpg", "author": "FoeNyx, France", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3AFraiseFruitPhoto.jpg"},
    "tomato": {"url": "https://upload.wikimedia.org/wikipedia/commons/d/d2/Tomatoes_plain_and_sliced.jpg", "author": "\u00a9 2005 User:FoeNyx", "license": "CC BY-SA 3.0", "source": "https://commons.wikimedia.org/wiki/File%3ATomatoes_plain_and_sliced.jpg"},
    "vegetable": {"url": "https://upload.wikimedia.org/wikipedia/commons/9/98/Vegetables_Market_in_Northern_Ghana.jpg", "author": "Ibn Shiraz", "license": "CC BY-SA 4.0", "source": "https://commons.wikimedia.org/wiki/File%3AVegetables_Market_in_Northern_Ghana.jpg"},
}

LOGO_PALETTE = [
    ("#2e7d32", "#a5d6a7"), ("#1565c0", "#90caf9"), ("#6a1b9a", "#ce93d8"),
    ("#e65100", "#ffcc80"), ("#00695c", "#80cbc4"), ("#4e342e", "#bcaaa4"),
    ("#827717", "#dce775"), ("#ad1457", "#f48fb1"), ("#283593", "#9fa8da"),
    ("#37474f", "#b0bec5"),
]

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

def random_postcode(area: str, rng: random.Random) -> str:
    inward_num = rng.randint(1, 9)
    letters = "".join(rng.choice("ABDEFGHJLNPQRSTUWXYZ") for _ in range(2))
    outward_num = rng.randint(1, 9)
    if rng.random() < 0.3:
        outward = f"{area}{outward_num}{rng.choice('AB')}"
    else:
        outward = f"{area}{outward_num}"
    return f"{outward} {inward_num}{letters}"

def jitter(lat, lon, rng):
    return (
        round(lat + rng.uniform(-0.15, 0.15), 5),
        round(lon + rng.uniform(-0.15, 0.15), 5),
    )

def price_for(rng, low, high):
    v = rng.uniform(low, high)
    if rng.random() < 0.4:
        v = round(v) - 0.05 if round(v) > low else round(v * 2) / 2
        v = max(low, min(high, v))
    return round(v, 2)

def _logo_initials(name: str) -> str:
    parts = [p for p in re.split(r"[\s\-&]+", name) if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return (name[:2] if len(name) >= 2 else name[:1]).upper()

def _product_icon(slug_key: str) -> dict:
    return PRODUCT_ICON_MAP.get(slug_key, {"shape": "crate", "bg": "#f5f5f5", "fg": "#616161", "glyph": "▦"})

def _write_logo_svg(path: Path, org_name: str, org_slug: str) -> None:
    initials = _logo_initials(org_name)
    # Filesystem-independent determinism: palette from slug hash, NOT the shared
    # rng stream (regen must be byte-identical whether or not images/ exists).
    h = int(hashlib.md5(org_slug.encode()).hexdigest()[:2], 16)
    bg, fg = LOGO_PALETTE[h % len(LOGO_PALETTE)]
    title = html.escape(org_name)
    # Simple farm monogram: circle + initials + subtle field lines
    svg = f"""<!-- CC0 1.0 — generated placeholder logo for demo only -->\n<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"400\" height=\"400\" viewBox=\"0 0 400 400\" role=\"img\" aria-label=\"{title} logo\">\n<title>{title} logo</title>\n<rect width=\"400\" height=\"400\" rx=\"24\" fill=\"{bg}\"/>\n<circle cx=\"200\" cy=\"170\" r=\"96\" fill=\"white\" opacity=\"0.92\"/>\n<circle cx=\"200\" cy=\"170\" r=\"84\" fill=\"none\" stroke=\"{fg}\" stroke-width=\"6\"/>\n<text x=\"200\" y=\"196\" text-anchor=\"middle\" font-family=\"sans-serif\" font-weight=\"700\" font-size=\"64\" fill=\"{fg}\">{html.escape(initials)}</text>\n<g stroke=\"{fg}\" stroke-linecap=\"round\" opacity=\"0.35\">\n  <path d=\"M40 300 Q200 250 360 300\" fill=\"none\" stroke-width=\"8\"/>\n  <path d=\"M40 330 Q200 280 360 330\" fill=\"none\" stroke-width=\"6\"/>\n</g>\n<text x=\"200\" y=\"365\" text-anchor=\"middle\" font-family=\"sans-serif\" font-size=\"13\" letter-spacing=\"0.08em\" fill=\"{fg}\" opacity=\"0.9\">{title.upper()}</text>\n</svg>\n"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(svg, encoding="utf-8")

def _write_product_svg(path: Path, prod_name: str, prod_slug: str) -> None:
    icon = _product_icon(prod_slug)
    bg, fg = icon["bg"], icon["fg"]
    title = html.escape(prod_name)
    slug_label = html.escape(prod_slug)
    # Filesystem-independent determinism: accent from slug hash, not shared rng.
    h = int(hashlib.md5(prod_slug.encode()).hexdigest()[:2], 16)
    accent = "#ffffff" if h % 2 == 0 else fg
    svg = f"""<!-- CC0 1.0 — generated placeholder product image for demo only -->\n<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"800\" height=\"600\" viewBox=\"0 0 800 600\" role=\"img\" aria-label=\"{title}\">\n<title>{title}</title>\n<rect width=\"800\" height=\"600\" rx=\"16\" fill=\"{bg}\"/>\n<rect x=\"48\" y=\"48\" width=\"704\" height=\"404\" rx=\"16\" fill=\"white\" opacity=\"0.96\" stroke=\"{fg}\" stroke-width=\"2\"/>\n<circle cx=\"400\" cy=\"220\" r=\"92\" fill=\"{fg}\" opacity=\"0.12\"/>\n<circle cx=\"400\" cy=\"220\" r=\"72\" fill=\"{fg}\" opacity=\"0.18\"/>\n<circle cx=\"418\" cy=\"198\" r=\"10\" fill=\"{accent}\" opacity=\"0.9\"/>\n<text x=\"400\" y=\"382\" text-anchor=\"middle\" font-family=\"sans-serif\" font-weight=\"700\" font-size=\"28\" fill=\"{fg}\">{title}</text>\n<text x=\"400\" y=\"412\" text-anchor=\"middle\" font-family=\"sans-serif\" font-size=\"13\" letter-spacing=\"0.06em\" fill=\"{fg}\" opacity=\"0.65\">{slug_label} · dfc-pt:{slug_label}</text>\n</svg>\n"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(svg, encoding="utf-8")

def make_organization(idx, tmpl, loc, rng):
    name_core, suffix = tmpl
    name = f"{name_core} {suffix}"
    org_slug = slug(f"{name_core}-{suffix}-{loc['city']}".lower())
    base = f"{BASE_IRI}/Enterprises/{org_slug}"
    vat_num = f"GB{''.join(str(rng.randint(0,9)) for _ in range(9))}"
    email = f"hello@{slug(name_core)}-{slug(loc['city'])}.example"
    phone = f"+44 1{''.join(str(rng.randint(0,9)) for _ in range(3))} {rng.randint(100000,999999)}"
    postcode = random_postcode(loc["postcode_area"], rng)
    assert POSTCODE_RE.match(postcode), postcode
    lat, lon = jitter(loc["lat"], loc["lon"], rng)
    street_num = rng.randint(1, 120)
    street = f"{street_num} {rng.choice(STREETS)}"
    contact = f"{rng.choice(CONTACT_FIRST)} {rng.choice(CONTACT_LAST)}"
    desc = rng.choice([
        f"Small agroecological farm supplying {loc['city']} and surrounds.",
        f"Family-run holding on the edge of {loc['region']}, organic since 2018.",
        f"Community market garden and orchard serving {loc['city']} box scheme.",
        f"Pasture-fed livestock and seasonal veg from the {loc['region']} hills.",
    ])
    return {
        "name": name,
        "slug": org_slug,
        "base_iri": base,
        "csv_iri": f"{CSV_BASE}/enterprises/{org_slug}/",
        "vat": vat_num,
        "email": email,
        "phone": phone,
        "website": f"https://www.{slug(name_core)}-{slug(loc['city'])}.example",
        "contact": contact,
        "desc": desc,
        "long_desc": desc + " Members collect on Fridays or opt for local delivery.",
        "loc": loc,
        "street": street,
        "postcode": postcode,
        "lat": str(lat),
        "lon": str(lon),
    }

def build(args):
    rng = random.Random(args.seed)
    out_root = Path(args.output)
    csv_root = out_root / "csv"
    images_root = out_root / "images"
    logos_root = images_root / "logos"
    products_root = images_root / "products"
    out_root.mkdir(parents=True, exist_ok=True)
    csv_root.mkdir(parents=True, exist_ok=True)
    images_root.mkdir(parents=True, exist_ok=True)
    logos_root.mkdir(parents=True, exist_ok=True)
    products_root.mkdir(parents=True, exist_ok=True)

    images_mode = getattr(args, "images_mode", "placeholder")
    # Absolute hosting base for image refs (e.g. jsDelivr commit-pinned URL).
    # Empty (default) keeps repo-relative paths like images/logos/<slug>.svg,
    # which only resolve for consumers serving the repo tree.
    images_base_url = getattr(args, "images_base_url", "") or ""
    images_base_url = images_base_url.rstrip("/")

    def img_ref(rel: str) -> str:
        return f"{images_base_url}/{rel}" if images_base_url else rel
    # Pick 10 producers deterministically
    producers = []
    templates = rng.sample(PRODUCER_TEMPLATES, k=args.producers)
    locs = rng.sample(LOCATIONS, k=args.producers) if args.producers <= len(LOCATIONS) else [rng.choice(LOCATIONS) for _ in range(args.producers)]
    for i in range(args.producers):
        producers.append(make_organization(i, templates[i], locs[i], rng))

    # Shuffle products pool deterministically and assign
    pool = PRODUCT_POOL[:]
    rng.shuffle(pool)
    assignments = {p["slug"]: [] for p in producers}
    per_producer = []
    for _ in range(args.producers):
        per_producer.append(rng.choice([3, 4, 4, 5]))
    total_needed = sum(per_producer)
    idx = 0
    for pi, p in enumerate(producers):
        n = per_producer[pi]
        chosen = []
        for _ in range(n):
            if idx >= len(pool):
                rng.shuffle(pool)
                idx = 0
            chosen.append(pool[idx])
            idx += 1
        random.shuffle(chosen) if False else None
        assignments[p["slug"]] = chosen

    # Build JSON-LD graphs and CSV rows
    org_graph = []
    addr_graph = []
    product_graph = []
    catalog_graph = []  # CatalogItems + Offers with nested Prices

    csv_enterprises = []
    csv_addresses = []
    csv_products = []
    csv_customer_cats = []
    csv_prices = []
    csv_catalog_items = []
    csv_offers = []

    # Image inventories (for manifest + attribution)
    logo_entries: dict[str, dict] = {}
    product_image_entries: dict[str, dict] = {}
    attribution_entries: list[dict] = []

    for org in producers:
        org_iri = org["base_iri"]
        org_csv_iri = org["csv_iri"]
        addr_iri = f"{org_iri}/Addresses/1"
        addr_csv_iri = f"{org_csv_iri}addresses/1/"
        cat_iri = f"{org_iri}/customerCategories/retail"
        cat_csv_iri = f"{org_csv_iri}customer-categories/retail/"

        # Generate CC0 logo SVG for this org (deterministic)
        logo_rel = f"images/logos/{org['slug']}.svg"
        logo_path = out_root / logo_rel
        _write_logo_svg(logo_path, org["name"], org["slug"])
        logo_entries[org["slug"]] = {
            "org": org["name"],
            "slug": org["slug"],
            "path": logo_rel,
            "url": img_ref(logo_rel),
            "license": "CC0-1.0",
            "source": "generated placeholder (CC0, no attribution required)",
        }

        # Organization JSON-LD (DFC v2 uses dfc-b:Organization, CSV uses Enterprise but same IRI works)
        org_node = {
            "@id": org_iri,
            "@type": "dfc-b:Organization",
            "dfc-b:name": org["name"],
            "dfc-b:hasDescription": org["desc"],
            "dfc-b:email": org["email"],
            "dfc-b:hasPhoneNumber": org["phone"],
            "dfc-b:websitePage": org["website"],
            "dfc-b:VATnumber": org["vat"],
            "dfc-b:VATStatus": False,
            "ofn:contact_name": org["contact"],
            "ofn:long_description": org["long_desc"],
            "dfc-b:hasAddress": addr_iri,
            "dfc-b:logo": img_ref(logo_rel),
        }
        supplies = []
        manages = []
        org_graph.append(org_node)

        addr_node = {
            "@id": addr_iri,
            "@type": "dfc-b:Address",
            "dfc-b:street": org["street"],
            "dfc-b:postcode": org["postcode"],
            "dfc-b:city": org["loc"]["city"],
            "dfc-b:hasCountry": "GB",
            "dfc-b:region": org["loc"]["region"],
            "dfc-b:latitude": float(org["lat"]) if rng.random() < 1 else org["lat"],
            "dfc-b:longitude": float(org["lon"]) if rng.random() < 1 else org["lon"],
        }
        addr_graph.append(addr_node)

        # CSV rows for org/address/category
        csv_enterprises.append({
            "urlid": org_csv_iri,
            "dfc-b:name": org["name"],
            "dfc-b:hasDescription": org["desc"],
            "dfc-b:email": org["email"],
            "dfc-b:VATnumber": org["vat"],
            "dfc-b:VATStatus": "False",
            "ofn:contact_name": org["contact"],
            "dfc-b:hasPhoneNumber": org["phone"],
            "dfc-b:websitePage": org["website"],
            "dfc-b:logo": img_ref(logo_rel),
        })
        csv_addresses.append({
            "urlid": addr_csv_iri,
            "dfc-b:addressOf": org_csv_iri,
            "dfc-b:hasStreet": org["street"],
            "dfc-b:hasPostalCode": org["postcode"],
            "dfc-b:hasCity": org["loc"]["city"],
            "dfc-b:hasCountry": "United Kingdom",
            "dfc-b:region": org["loc"]["region"],
            "dfc-b:latitude": org["lat"],
            "dfc-b:longitude": org["lon"],
        })
        csv_customer_cats.append({
            "urlid": cat_csv_iri,
            "dfc-b:name": "Retail",
            "dfc-b:definedBy": org_csv_iri,
        })

        # Products / CatalogItems / Offers / Prices
        prods = assignments[org["slug"]]
        for j, (prod_name, prod_slug, unit, price_range, qty_label) in enumerate(prods):
            prod_iri = f"{org_iri}/SuppliedProducts/{slug(prod_name)}-{j+1}"
            prod_csv_iri = f"{CSV_BASE}/supplied-products/{org['slug']}-{slug(prod_name)}-{j+1}"
            catalog_iri = f"{org_iri}/CatalogItems/{slug(prod_name)}-{j+1}"
            catalog_csv_iri = f"{CSV_BASE}/catalog-items/{org['slug']}-{slug(prod_name)}-{j+1}"
            price_iri = f"{catalog_iri}/Prices/1"
            price_csv_iri = f"{CSV_BASE}/prices/{org['slug']}-{slug(prod_name)}-{j+1}"
            offer_iri = f"{org_iri}/Offers/{slug(prod_name)}-{j+1}"
            offer_csv_iri = f"{CSV_BASE}/offers/{org['slug']}-{slug(prod_name)}-{j+1}"

            has_type_short = f"dfc-pt:{prod_slug}"
            has_type_full = f"{DFC_PT_PREFIX}{prod_slug}"

            price_val = price_for(rng, price_range[0], price_range[1])
            vat_rate = rng.choice([0.0, 0.0, 5.0, 20.0]) if "cheese" in prod_slug or "honey" in prod_slug or "juice" in prod_slug else rng.choice([0.0, 0.0, 0.0, 5.0])
            qty_value = 1.0
            if "kg" in qty_label: qty_value = 1.0; qty_unit = "dfc-m:Kilogram"
            elif "g" in qty_label: qty_value = 200.0 if "200" in qty_label else 150.0 if "150" in qty_label else 100.0; qty_unit = "dfc-m:Gram"
            elif "L" in qty_label: qty_value = 1.0; qty_unit = "dfc-m:Litre"
            else: qty_value = 1.0; qty_unit = "dfc-m:Piece"

            # Determine promo image for this product type
            # placeholder (default): local CC0 SVG at images/products/<slug>.svg
            # wikimedia: external CC-BY URL from WIKIMEDIA_IMAGES if available, else fallback to local SVG
            placeholder_rel = f"images/products/{prod_slug}.svg"
            placeholder_path = out_root / placeholder_rel
            # Only write once per product type (deterministic, idempotent)
            if prod_slug not in product_image_entries:
                if not placeholder_path.exists():
                    _write_product_svg(placeholder_path, prod_name, prod_slug)
                product_image_entries[prod_slug] = {
                    "productType": prod_slug,
                    "path": placeholder_rel,
                    "url": img_ref(placeholder_rel),
                    "license": "CC0-1.0",
                    "source": "generated placeholder (CC0)",
                    "dfc-pt": has_type_short,
                }
                # If wikimedia mode and we have a real URL for this slug, also record attribution stub
                if images_mode == "wikimedia" and prod_slug in WIKIMEDIA_IMAGES:
                    wm = WIKIMEDIA_IMAGES[prod_slug]
                    note = "wikimedia mode: dfc-b:Image will be wikimediaUrl; placeholder remains as fallback. Attribution required on demo site."
                    if wm.get("note"):
                        note += " File note: " + wm["note"]
                    attribution_entries.append({
                        "productType": prod_slug,
                        "dfc-pt": has_type_short,
                        "wikimediaUrl": wm["url"],
                        "author": wm["author"],
                        "license": wm["license"],
                        "source": wm["source"],
                        "usedAs": placeholder_rel,
                        "note": note,
                    })
                elif images_mode == "wikimedia":
                    attribution_entries.append({
                        "productType": prod_slug,
                        "dfc-pt": has_type_short,
                        "wikimediaUrl": None,
                        "author": None,
                        "license": "CC0-1.0 (placeholder fallback)",
                        "source": "generated placeholder (no Wikimedia match for this type)",
                        "usedAs": placeholder_rel,
                    })

            if images_mode == "wikimedia" and prod_slug in WIKIMEDIA_IMAGES:
                image_val = WIKIMEDIA_IMAGES[prod_slug]["url"]
            else:
                image_val = img_ref(placeholder_rel)

            # JSON-LD SuppliedProduct — note capital I in dfc-b:Image per OWL
            prod_node = {
                "@id": prod_iri,
                "@type": "dfc-b:SuppliedProduct",
                "dfc-b:name": prod_name,
                "dfc-b:description": f"{prod_name} from {org['name']} — {qty_label}. Grown/produced in {org['loc']['region']}.",
                "dfc-b:hasType": has_type_short,
                "dfc-b:hasQuantity": {
                    "@type": "dfc-b:QuantitativeValue",
                    "dfc-b:hasUnit": qty_unit,
                    "dfc-b:value": qty_value,
                },
                "dfc-b:suppliedBy": org_iri,
                "dfc-b:totalTheoreticalStock": rng.randint(20, 200),
                "dfc-b:Image": image_val,
            }
            product_graph.append(prod_node)
            supplies.append(prod_iri)

            has_sku = rng.random() < 0.15
            sku = f"{org['slug'][:4].upper()}-{slug(prod_name)[:6].upper()}-{j+1:02d}" if has_sku else ""
            stock_lim = rng.choice([20, 30, 50, 100, 0]) if rng.random() < 0.2 else rng.randint(10, 60)
            catalog_node = {
                "@id": catalog_iri,
                "@type": "dfc-b:CatalogItem",
                "dfc-b:references": prod_iri,
                "dfc-b:managedBy": org_iri,
                "dfc-b:stockLimitation": stock_lim,
                "dfc-b:offeredThrough": offer_iri,
            }
            if has_sku:
                catalog_node["dfc-b:sku"] = sku
            offer_node = {
                "@id": offer_iri,
                "@type": "dfc-b:Offer",
                "dfc-b:offersTo": cat_iri,
                "dfc-b:stockLimitation": stock_lim,
                "dfc-b:hasPrice": {
                    "@type": "dfc-b:Price",
                    "dfc-b:value": price_val,
                    "dfc-b:VATrate": vat_rate,
                    "dfc-b:hasUnit": "dfc-m:GBP",
                },
            }
            catalog_graph.extend([catalog_node, offer_node])
            manages.append(catalog_iri)

            # CSV rows
            csv_products.append({
                "urlid": prod_csv_iri,
                "dfc-b:suppliedBy": org_csv_iri,
                "dfc-b:hasType": has_type_full,
                "dfc-b:name": prod_name,
                "dfc-b:description": f"{prod_name} from {org['name']} — {qty_label}.",
                "dfc-b:URL": "",
                "dfc-b:Image": image_val,
            })
            csv_prices.append({
                "urlid": price_csv_iri,
                "dfc-b:value": str(price_val),
                "dfc-b:hasUnit": "dfc-m:GBP",
            })
            csv_catalog_items.append({
                "urlid": catalog_csv_iri,
                "dfc-b:references": prod_csv_iri,
                "dfc-b:managedBy": org_csv_iri,
                "dfc-b:sku": sku,
                "dfc-b:stockLimitation": str(stock_lim),
            })
            csv_offers.append({
                "urlid": offer_csv_iri,
                "dfc-b:offers": catalog_csv_iri,
                "dfc-b:offeredTo": cat_csv_iri,
                "dfc-b:hasPrice": price_csv_iri,
                "dfc-b:stockLimitation": str(stock_lim),
            })

        # patch org node with supplies/manages arrays
        org_node["dfc-b:supplies"] = supplies
        org_node["dfc-b:manages"] = manages

    # Write JSON-LD files
    def write_jsonld(path, graph, extra_context=False):
        doc = {"@context": CONTEXT_V2, "@graph": graph}
        path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    write_jsonld(out_root / "organizations.jsonld", org_graph)
    write_jsonld(out_root / "addresses.jsonld", addr_graph)
    write_jsonld(out_root / "supplied_products.jsonld", product_graph)
    write_jsonld(out_root / "catalog_items.jsonld", catalog_graph)

    combined = org_graph + addr_graph + product_graph + catalog_graph
    for org in producers:
        combined.append({
            "@id": f"{org['base_iri']}/customerCategories/retail",
            "@type": "dfc-b:CustomerCategory",
            "dfc-b:name": "Retail",
            "dfc-b:definedBy": org["base_iri"],
        })
    write_jsonld(out_root / "demo_uk_local_food.jsonld", combined)

    # Write image manifests (no timestamps — output must be byte-identical for same seed)
    images_manifest = {
        "seed": args.seed,
        "producers": args.producers,
        "imagesMode": images_mode,
        "imagesBaseUrl": images_base_url,
        "context": CONTEXT_V2,
        "logos": sorted(logo_entries.values(), key=lambda x: x["slug"]),
        "productImages": sorted(product_image_entries.values(), key=lambda x: x["productType"]),
        "note": "All placeholder SVGs are CC0 1.0 (no attribution required). In wikimedia mode, dfc-b:Image is an external Wikimedia URL and ATTRIBUTION.json must be displayed on the demo site.",
    }
    (out_root / "images_manifest.json").write_text(json.dumps(images_manifest, indent=2) + "\n", encoding="utf-8")

    attribution = {
        "mode": images_mode,
        "seed": args.seed,
        "licenses": {
            "placeholder": "CC0-1.0 — no attribution required. https://creativecommons.org/publicdomain/zero/1.0/",
            "wikimedia": "Per-image CC-BY / CC-BY-SA — attribution required (see entries). Placeholder entries remain CC0.",
        },
        "entries": sorted(attribution_entries, key=lambda x: x["productType"]) if attribution_entries else [],
        "readme": "In placeholder mode this file lists fallback placeholders (CC0). In wikimedia mode it lists the Wikimedia source URLs that are actually used as dfc-b:Image (require attribution on the demo site). Add the attribution footer to the demo UI.",
    }
    (out_root / "ATTRIBUTION.json").write_text(json.dumps(attribution, indent=2) + "\n", encoding="utf-8")

    # Images README (CC0 note)
    (images_root / "README.md").write_text(
        "# Images — CC0 placeholders (generated)\n\n"
        "All SVGs in `logos/` and `products/` are **CC0 1.0** placeholders generated by `scripts/generate_demo_uk_local_food.py`.\n"
        "No attribution required, no external hotlink, no brand risk. They use the DFC predicates `dfc-b:logo` (single URI, lower-case `l`) and `dfc-b:Image` (capital `I`) with relative paths like `images/logos/<slug>.svg` — matching the DFC spec example `catalog1/image1.jpg` style.\n\n"
        "With `--images-mode wikimedia`, `dfc-b:Image` becomes an external Wikimedia Commons URL (e.g. `https://upload.wikimedia.org/...`) and `ATTRIBUTION.json` lists the `author`/`license`/`source` per product type for the demo site footer.\n"
        "In `placeholder` mode (default) `ATTRIBUTION.json` only contains placeholder entries — still CC0.\n\n"
        "Do not commit real producer logos here without a licence.\n",
        encoding="utf-8",
    )

    # Write CSVs
    def write_csv(path, rows, fieldnames):
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames, quoting=csv.QUOTE_MINIMAL)
            w.writeheader()
            w.writerows(rows)

    write_csv(csv_root / "01_enterprises.csv", csv_enterprises,
              ["urlid", "dfc-b:name", "dfc-b:hasDescription", "dfc-b:email", "dfc-b:VATnumber", "dfc-b:VATStatus", "ofn:contact_name", "dfc-b:hasPhoneNumber", "dfc-b:websitePage", "dfc-b:logo"])
    write_csv(csv_root / "02_addresses.csv", csv_addresses,
              ["urlid", "dfc-b:addressOf", "dfc-b:hasStreet", "dfc-b:hasPostalCode", "dfc-b:hasCity", "dfc-b:hasCountry", "dfc-b:region", "dfc-b:latitude", "dfc-b:longitude"])
    write_csv(csv_root / "03_supplied_products.csv", csv_products,
              ["urlid", "dfc-b:suppliedBy", "dfc-b:hasType", "dfc-b:name", "dfc-b:description", "dfc-b:URL", "dfc-b:Image"])
    write_csv(csv_root / "04_customer_categories.csv", csv_customer_cats,
              ["urlid", "dfc-b:name", "dfc-b:definedBy"])
    write_csv(csv_root / "05_prices.csv", csv_prices,
              ["urlid", "dfc-b:value", "dfc-b:hasUnit"])
    write_csv(csv_root / "06_catalog_items.csv", csv_catalog_items,
              ["urlid", "dfc-b:references", "dfc-b:managedBy", "dfc-b:sku", "dfc-b:stockLimitation"])
    write_csv(csv_root / "07_offers.csv", csv_offers,
              ["urlid", "dfc-b:offers", "dfc-b:offeredTo", "dfc-b:hasPrice", "dfc-b:stockLimitation"])

    # Summary
    print(f"Wrote {len(org_graph)} organizations, {len(addr_graph)} addresses, {len(product_graph)} products, {len(catalog_graph)//2} catalog items (+ offers)")
    print(f"Images: {len(logo_entries)} logos, {len(product_image_entries)} product types (mode={images_mode}) → {images_root}/")
    print(f"Manifest: {out_root}/images_manifest.json  Attribution: {out_root}/ATTRIBUTION.json")
    print(f"CSV files in {csv_root}")
    return {
        "organizations": len(org_graph),
        "addresses": len(addr_graph),
        "products": len(product_graph),
        "catalog_items": len(catalog_graph)//2,
        "imagesMode": images_mode,
        "logos": len(logo_entries),
        "productImages": len(product_image_entries),
        "out_root": str(out_root),
        "csv_root": str(csv_root),
    }

def main():
    ap = argparse.ArgumentParser(description="Generate UK demo data with CC0 placeholder images (or wikimedia photorealism).")
    ap.add_argument("--seed", type=int, default=42, help="RNG seed (deterministic output)")
    ap.add_argument("--producers", type=int, default=10, help="Number of fictional producers")
    ap.add_argument("--output", type=str, default="fixtures/demo_uk_local_food", help="Output directory")
    ap.add_argument("--images-mode", type=str, default="placeholder", choices=["placeholder", "wikimedia"],
                    help="placeholder: local CC0 SVGs (default, no attribution). wikimedia: dfc-b:Image uses external Wikimedia CC-BY URLs where available (requires ATTRIBUTION display).")
    ap.add_argument("--images-base-url", type=str, default="",
                    help="Absolute base URL prepended to local image refs (dfc-b:logo/dfc-b:Image), e.g. https://cdn.jsdelivr.net/gh/<org>/<repo>@<sha>/fixtures/demo_uk_local_food. Empty (default) keeps repo-relative paths.")
    args = ap.parse_args()
    build(args)

if __name__ == "__main__":
    main()
