# Cémantix Solver — Setup Guide

This script runs every night for free on GitHub.
It finds today's Cémantix answer and writes it to your Google Sheet.
Make.com then reads the sheet, generates hints with AI, and posts to WordPress.

You do nothing after the one-time setup below.

---

## What you need before starting

- A Google account (Gmail) — you almost certainly have one
- A GitHub account — free at github.com
- A Make.com account — free at make.com
- Your WordPress site with a category created for Cémantix posts

---

## Step 1 — Create your Google Sheet

1. Go to sheets.google.com
2. Click the + button to create a new spreadsheet
3. Name it exactly: **Cémantix Daily**
4. In Row 1, type these headers — one per cell, in this exact order:

```
date | date_iso | puzzle_number | secret_word | mots_proches | post_title | post_slug | meta_description | status
```

That's 9 columns. Leave all other rows empty — the script fills them in automatically.

---

## Step 2 — Create Google credentials (service account)

This gives GitHub permission to write to your Sheet. Done once, never again.

1. Go to **console.cloud.google.com** (sign in with your Google account)
2. Click **Select a project** at the top → **New Project** → name it "cemantix" → **Create**
3. In the search bar, search **Google Sheets API** → click it → click **Enable**
4. In the left menu click **APIs & Services** → **Credentials**
5. Click **+ Create Credentials** → **Service Account**
6. Name it **cemantix-bot** → click **Done** (skip the optional steps)
7. You'll see cemantix-bot listed — click on it
8. Click the **Keys** tab → **Add Key** → **Create new key** → **JSON** → **Create**
9. A JSON file downloads automatically — **keep this file safe**
10. Open the JSON file with Notepad — select all text → copy it
11. Also copy the **service account email** — it looks like:
    `cemantix-bot@cemantix-123456.iam.gserviceaccount.com`

Now share the Sheet with the service account:
1. Go back to your Google Sheet
2. Click **Share** (top right)
3. Paste the service account email → set to **Editor** → click **Send**

---

## Step 3 — Create a GitHub account and upload files

1. Go to **github.com** → Sign up (free)
2. Click the **+** icon (top right) → **New repository**
3. Name it **cemantix-automation** → set to **Private** → click **Create repository**
4. Click **uploading an existing file**
5. Upload these files:
   - `cemantix_solver.py`
   - `cemantix_dict.txt` ← download this first (see below)
6. For the workflow file, you need to create a folder path:
   - Click **Add file** → **Create new file**
   - In the filename box type: `.github/workflows/daily.yml`
   - Copy-paste the contents of `daily.yml` into the editor
   - Click **Commit changes**

**Where to get cemantix_dict.txt:**
- Go to: github.com/fralps/cemantix-solver/tree/main/dictionnaries
- Download `french_fat.txt`
- Rename the file to `cemantix_dict.txt`
- Upload it to your GitHub repo

---

## Step 4 — Add secrets to GitHub

1. In your GitHub repo, click **Settings** (top menu)
2. In the left sidebar click **Secrets and variables** → **Actions**
3. Click **New repository secret** and add this one secret:

| Name | Value |
|------|-------|
| `GOOGLE_CREDENTIALS` | Paste the entire contents of the JSON file you downloaded in Step 2 |

That's the only secret needed. The script reads everything else automatically.

---

## Step 5 — Test it manually

1. In your GitHub repo, click the **Actions** tab
2. Click **Cémantix Daily Solver** in the left list
3. Click **Run workflow** → **Run workflow** (green button)
4. Click the running job to watch the live logs
5. Wait 5–25 minutes (depends on dictionary size)
6. When it finishes, check your Google Sheet — a new row should appear

If you see the row with the secret word, the whole solver part is working.

---

## Step 6 — Set up Make.com (you said you know this part)

In Make.com, create a scenario with these modules:

**Module 1 — Google Sheets: Watch Rows**
- Connect your Google account
- Select sheet: "Cémantix Daily"
- Watch for new rows in the status column = "new"
- Schedule: every 15 minutes

**Module 2 — OpenAI or Claude: Generate hints**
- Prompt: use secret_word from the sheet row
- Ask it to generate 3 French hints (vague → medium → strong)
- You already know how to do this part

**Module 3 — WordPress: Create Post**
- Title: use post_title from the sheet
- Slug: use post_slug from the sheet
- Content: build your HTML template using all the columns
- Meta description: use meta_description from the sheet
- Status: publish

**Module 4 — Google Sheets: Update Row**
- Change the "status" column from "new" to "done"
- This stops Make.com from processing the same row twice

---

## Daily flow (automatic, every night)

```
00:05 Paris time
GitHub Actions runs the solver
       ↓
Finds today's secret word + mots proches
       ↓
Writes one new row to your Google Sheet (status = "new")
       ↓
Make.com detects the new row (within 15 min)
       ↓
Generates hints with AI
       ↓
Publishes post to WordPress
       ↓
Updates row status to "done"
```

---

## If something breaks

**Script fails on GitHub Actions:**
- Click the failed job → read the log → it tells you exactly what went wrong
- Most common: credentials.json permissions (re-share the Sheet with the service account email)

**Make.com doesn't trigger:**
- Check that the row status is "new" (not "done" or empty)
- Make sure Make.com scenario is turned ON (toggle in bottom left)

**Post not appearing in WordPress:**
- Check WordPress → Posts → All Posts → look for Draft or Pending status
- Check your WordPress Application Password is correct

---

## Files in this folder

```
cemantix_solver.py              ← The solver script
cemantix_dict.txt               ← French dictionary (you add this)
.github/workflows/daily.yml     ← GitHub Actions schedule
README.md                       ← This file
```
