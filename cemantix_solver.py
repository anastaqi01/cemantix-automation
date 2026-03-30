"""
╔══════════════════════════════════════════════════════════════╗
║            CÉMANTIX SOLVER — Google Sheets Writer           ║
║                                                              ║
║  What this script does (and ONLY this):                     ║
║  1. Gets today's puzzle number from Cémantix                ║
║  2. Finds the secret word by brute-forcing the score API    ║
║  3. Collects top 5 semantically close words (mots proches)  ║
║  4. Writes one new row to your Google Sheet                  ║
║                                                              ║
║  Make.com then reads that row, generates hints via AI,      ║
║  and publishes the full post to WordPress. You do nothing.  ║
║                                                              ║
║  REQUIREMENTS:                                               ║
║    pip install requests gspread google-auth                  ║
║                                                              ║
║  FILES NEEDED:                                               ║
║    cemantix_dict.txt  — French word list (one word per line) ║
║    credentials.json   — Google Service Account key          ║
╚══════════════════════════════════════════════════════════════╝
"""

import os
import re
import time
import json
import random
import logging
import requests
import gspread
from datetime import datetime, timezone, timedelta
from google.oauth2.service_account import Credentials

# ─────────────────────────────────────────────────────────────
# CONFIG — edit these two lines, everything else is automatic
# ─────────────────────────────────────────────────────────────
SHEET_NAME  = "Cémantix Daily"   # exact name of your Google Sheet
DICT_FILE   = "cemantix_dict.txt" # French dictionary file

# ─────────────────────────────────────────────────────────────
# CONSTANTS — do not change
# ─────────────────────────────────────────────────────────────
CEMANTIX_BASE  = "https://cemantix.certitudes.org"
SCORE_URL      = f"{CEMANTIX_BASE}/score"
PARIS_TZ       = timezone(timedelta(hours=1))  # UTC+1 (winter). Change to +2 in summer

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer":    f"{CEMANTIX_BASE}/",
    "Accept":     "application/json",
    "Content-Type": "application/x-www-form-urlencoded",
}

MONTHS_FR = {
    1:"janvier", 2:"février", 3:"mars", 4:"avril",
    5:"mai", 6:"juin", 7:"juillet", 8:"août",
    9:"septembre", 10:"octobre", 11:"novembre", 12:"décembre"
}

SCOPES = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive",
]

# ─────────────────────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────────────────────
os.makedirs("logs", exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("logs/solver.log", encoding="utf-8"),
        logging.StreamHandler(),
    ]
)
log = logging.getLogger(__name__)


# ═════════════════════════════════════════════════════════════
# PART 1 — Get today's puzzle number
# ═════════════════════════════════════════════════════════════
def get_puzzle_number() -> int:
    """
    Tries to scrape the puzzle number from the Cémantix homepage.
    Falls back to calculating it from the known start date if scraping fails.
    """
    log.info("Getting today's puzzle number...")
    try:
        r = requests.get(CEMANTIX_BASE, headers=HEADERS, timeout=20)
        r.raise_for_status()

        # Try common patterns in the page HTML
        for pattern in [
            r'data-puzzle-number=["\'](\d+)["\']',
            r'"numero"\s*:\s*(\d+)',
            r'puzzleNumber\s*=\s*(\d+)',
            r'numero\s*=\s*(\d+)',
        ]:
            match = re.search(pattern, r.text)
            if match:
                n = int(match.group(1))
                log.info(f"Scraped puzzle number: #{n}")
                return n

    except Exception as e:
        log.warning(f"Scraping failed: {e}")

    # Fallback calculation — Cémantix #1 launched on 2022-01-07
    start = datetime(2022, 1, 7, tzinfo=PARIS_TZ)
    today = datetime.now(PARIS_TZ)
    n = (today - start).days + 1
    log.warning(f"Using calculated puzzle number: #{n}")
    return n


# ═════════════════════════════════════════════════════════════
# PART 2 — Score a single word
# ═════════════════════════════════════════════════════════════
def score_word(word: str, puzzle_n: int) -> float | None:
    """
    Sends one word to the Cémantix scoring API.
    Returns a float 0.0–1.0, or None if the word is unknown / request failed.
    A score of exactly 1.0 means this IS the secret word.
    """
    try:
        r = requests.post(
            SCORE_URL,
            data={"word": word, "n": puzzle_n},
            headers=HEADERS,
            timeout=8,
        )
        if r.status_code == 200:
            data = r.json()
            if "score" in data:
                return float(data["score"])
        return None
    except Exception:
        return None


# ═════════════════════════════════════════════════════════════
# PART 3 — Load the French dictionary
# ═════════════════════════════════════════════════════════════
def load_dictionary() -> list[str]:
    """
    Reads cemantix_dict.txt — one French word per line.
    Download from: github.com/fralps/cemantix-solver → dictionnaries/french_fat.txt
    Rename it to cemantix_dict.txt and put it in the same folder as this script.
    """
    if not os.path.exists(DICT_FILE):
        raise FileNotFoundError(
            f"\n\n❌ Dictionary file '{DICT_FILE}' not found!\n"
            "Download french_fat.txt from github.com/fralps/cemantix-solver/tree/main/dictionnaries\n"
            "and rename it to cemantix_dict.txt in this folder.\n"
        )
    with open(DICT_FILE, "r", encoding="utf-8") as f:
        words = [line.strip().lower() for line in f if line.strip()]
    log.info(f"Dictionary loaded: {len(words):,} words")
    return words


# ═════════════════════════════════════════════════════════════
# PART 4 — Brute-force solver
# ═════════════════════════════════════════════════════════════
def find_secret_word(puzzle_n: int, words: list[str]) -> tuple[str, list[str]]:
    """
    Submits words one by one until it finds the secret word (score = 1.0).
    
    Returns:
        secret_word  — the answer (uppercase string)
        mots_proches — top 5 high-scoring nearby words (for your site content)
    
    The dictionary is shuffled each run so every day explores in a different order,
    avoiding patterns that might get rate-limited.
    """
    log.info(f"Starting solver for puzzle #{puzzle_n}...")

    scored   = []        # list of (word, score) for high-scoring words
    secret   = None
    shuffled = words.copy()
    random.shuffle(shuffled)

    BATCH          = 50    # words per batch before pausing
    BATCH_DELAY    = 1.2   # seconds between batches (polite rate limiting)
    TRACK_ABOVE    = 0.35  # only keep words scoring above this threshold

    for i, word in enumerate(shuffled):

        score = score_word(word, puzzle_n)

        if score is None:
            continue  # word not in Cémantix vocabulary — skip

        if score >= 1.0:
            # Found it!
            secret = word
            log.info(f"✅ SECRET WORD FOUND: '{word.upper()}' after {i+1:,} attempts")
            break

        if score > TRACK_ABOVE:
            scored.append((word, score))

        # Progress update every 500 words
        if i > 0 and i % 500 == 0:
            if scored:
                best_w, best_s = max(scored, key=lambda x: x[1])
                log.info(f"  {i:,} words tried | best so far: '{best_w}' ({best_s:.4f})")
            else:
                log.info(f"  {i:,} words tried | no close match yet")

        # Pause between batches
        if i % BATCH == 0:
            time.sleep(BATCH_DELAY)

    # If the full dictionary was exhausted without a 1.0 hit (very rare),
    # use the highest-scoring word as a best guess
    if secret is None:
        if scored:
            secret, best_score = max(scored, key=lambda x: x[1])
            log.warning(
                f"Full dictionary exhausted. Best guess: '{secret}' (score {best_score:.4f}). "
                "Consider expanding the dictionary file."
            )
        else:
            log.error("Could not find the secret word at all — check dictionary and API connectivity.")
            return "INCONNU", []

    # Collect top 5 nearby words (excluding the secret word itself)
    top5 = [
        w for w, s in sorted(scored, key=lambda x: x[1], reverse=True)
        if w != secret
    ][:5]

    log.info(f"Mots proches: {top5}")
    return secret.upper(), top5


# ═════════════════════════════════════════════════════════════
# PART 5 — Build the data row
# ═════════════════════════════════════════════════════════════
def build_row(puzzle_n: int, secret_word: str, mots_proches: list[str]) -> dict:
    """
    Builds the dictionary that will be written as one row in Google Sheets.
    Make.com reads every column by its header name, so keep headers consistent.
    
    Columns written:
      date            — "29 mars 2026"          (human-readable French date)
      date_iso        — "2026-03-29"             (machine-readable, for Make.com conditions)
      puzzle_number   — 1487                     (integer)
      secret_word     — "CHEVAL"                 (UPPERCASE)
      mots_proches    — "poulain, jument, ..."   (comma-separated string)
      post_title      — "Cémantix 1487 — ..."    (ready-made title for WordPress)
      post_slug       — "cemantix-1487-indice-solution-29-mars-2026"
      meta_description— pre-written SEO meta     (Make.com passes this to WordPress)
      status          — "new"                    (Make.com sets to "done" after posting)
    """
    today   = datetime.now(PARIS_TZ)
    day     = today.day
    month   = MONTHS_FR[today.month]
    year    = today.year
    n       = puzzle_n

    date_fr   = f"{day} {month} {year}"
    date_iso  = today.strftime("%Y-%m-%d")
    slug_date = f"{day:02d}-{month}-{year}"

    title = f"Cémantix {n} — Indice et Solution du {date_fr}"
    slug  = f"cemantix-{n}-indice-solution-{slug_date}"
    meta  = (
        f"Vous bloquez sur le Cémantix du {date_fr} ? "
        f"Découvrez nos indices et la solution complète du mot #{n}. "
        f"Sans spoiler immédiat."
    )

    return {
        "date":             date_fr,
        "date_iso":         date_iso,
        "puzzle_number":    n,
        "secret_word":      secret_word,
        "mots_proches":     ", ".join(mots_proches) if mots_proches else "",
        "post_title":       title,
        "post_slug":        slug,
        "meta_description": meta,
        "status":           "new",
    }


# ═════════════════════════════════════════════════════════════
# PART 6 — Write row to Google Sheets
# ═════════════════════════════════════════════════════════════
def write_to_sheet(row: dict) -> bool:
    """
    Appends one row to the Google Sheet.
    
    The sheet must have these exact headers in Row 1 (in this order):
      date | date_iso | puzzle_number | secret_word | mots_proches |
      post_title | post_slug | meta_description | status
    
    Authentication uses credentials.json — the Google Service Account key file
    you downloaded from Google Cloud Console (see README for instructions).
    """
    creds_file = "credentials.json"

    # GitHub Actions passes credentials as an env variable — handle both cases
    creds_json_str = os.environ.get("GOOGLE_CREDENTIALS")
    if creds_json_str:
        # Running on GitHub Actions — credentials injected as environment variable
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tmp:
            tmp.write(creds_json_str)
            creds_file = tmp.name
        log.info("Using GOOGLE_CREDENTIALS from environment variable")
    elif not os.path.exists(creds_file):
        raise FileNotFoundError(
            "\n\n❌ credentials.json not found!\n"
            "Download your Google Service Account key from Google Cloud Console.\n"
            "See README.md Step 2 for instructions.\n"
        )

    try:
        creds  = Credentials.from_service_account_file(creds_file, scopes=SCOPES)
        client = gspread.authorize(creds)
        sheet  = client.open(SHEET_NAME).sheet1

        # Read existing headers from row 1 to write columns in correct order
        headers = sheet.row_values(1)

        if not headers:
            # Sheet is empty — write headers first
            headers = list(row.keys())
            sheet.append_row(headers)
            log.info("Headers written to empty sheet")

        # Build the row in the correct column order
        new_row = [row.get(h, "") for h in headers]
        sheet.append_row(new_row, value_input_option="USER_ENTERED")

        log.info(f"✅ Row written to Google Sheet: puzzle #{row['puzzle_number']} | word: {row['secret_word']}")
        return True

    except Exception as e:
        log.error(f"Google Sheets write failed: {e}")
        return False
    finally:
        # Clean up temp file if created
        if creds_json_str and os.path.exists(creds_file):
            os.unlink(creds_file)


# ═════════════════════════════════════════════════════════════
# PART 7 — Save local backup (always, even if Sheets fails)
# ═════════════════════════════════════════════════════════════
def save_backup(row: dict):
    """
    Saves today's result as a JSON file locally.
    This is your safety net — if Google Sheets fails, you can see the answer here.
    GitHub Actions stores these as downloadable artifacts for 7 days.
    """
    os.makedirs("results", exist_ok=True)
    path = f"results/{row['date_iso']}_cemantix_{row['puzzle_number']}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(row, f, ensure_ascii=False, indent=2)
    log.info(f"Backup saved: {path}")


# ═════════════════════════════════════════════════════════════
# MAIN
# ═════════════════════════════════════════════════════════════
def main():
    log.info("━" * 55)
    log.info("  CÉMANTIX SOLVER STARTED")
    log.info("━" * 55)

    # Step 1 — Puzzle number
    puzzle_n = get_puzzle_number()

    # Step 2 — Load dictionary
    words = load_dictionary()

    # Step 3 — Find the secret word
    secret_word, mots_proches = find_secret_word(puzzle_n, words)

    # Step 4 — Build the data row
    row = build_row(puzzle_n, secret_word, mots_proches)

    log.info(f"Result → word: {secret_word} | mots proches: {mots_proches}")
    log.info(f"         title: {row['post_title']}")
    log.info(f"         slug:  {row['post_slug']}")

    # Step 5 — Save local backup first (always safe)
    save_backup(row)

    # Step 6 — Write to Google Sheets (Make.com picks this up)
    success = write_to_sheet(row)

    log.info("━" * 55)
    if success:
        log.info(f"  DONE ✅ — Cémantix #{puzzle_n} | {secret_word}")
        log.info("  Google Sheet updated → Make.com will post to WordPress")
    else:
        log.info(f"  DONE ⚠️  — Cémantix #{puzzle_n} | {secret_word}")
        log.info("  Sheet write failed — check results/ folder for backup")
    log.info("━" * 55)


if __name__ == "__main__":
    main()
