# CampusFind AI — AI-Powered University Lost & Found Management System

CampusFind AI is a full-stack university lost-and-found web application built with **Python + Flask**, **SQLite**, **Sentence Transformers**, **MobileNetV2 (TensorFlow/Keras)**, **Leaflet.js + OpenStreetMap**, **Chart.js**, and **Lucide Icons**.

---

## Key Features

- **Genuine Multi-Modal AI Matching Engine**
  - **Text Matching (45%)**: `sentence-transformers/all-MiniLM-L6-v2` (384-d semantic embeddings).
  - **Image Matching (30%)**: Pretrained `MobileNetV2` (ImageNet, global average pooling, 1280-d visual embeddings) with Pillow EXIF-safe preprocessing.
  - **Category Similarity (15%)**: Exact & configurable related-category matrix (`app/data/categories.json`).
  - **Location Similarity (10%)**: Haversine exponential decay + same-building match.
  - **Missing-data renormalization**: When a photo or location is missing, available weights rescale automatically to sum to 100%, and UI chips display which factors contributed.
- **Interactive Campus Map**: Leaflet + OpenStreetMap with configurable building coordinates (`app/data/campus.json` or Admin → Campus Locations), category/type filters, item popups, and a click-to-pin location picker.
- **AI Campus Assistant**: Retrieval-based natural-language chatbot grounded directly in SQLite (with an optional OpenAI-compatible `LLMResponder` adapter disabled by default).
- **Private Ownership Verification**: Claimants submit hidden identifying details; finders can store hidden notes; only administrators can inspect both side-by-side before approving or rejecting.
- **Instant In-App Notifications**: SQLite notifications + JavaScript polling bell.
- **Reward Points & Badges**: `+10` found report, `+50` returned item, `+10` verified helpful contribution, atomic `dedupe_key` ledger preventing duplicates, achievement badges, and campus leaderboard.
- **Admin Analytics Dashboard**: KPIs + 5 interactive Chart.js visualizations, user/report/match/claim management, and broadcast notifications.

---

## Quick Start (Local)

```bash
cd campusfind-ai
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 1. Install CPU PyTorch first (smaller, faster) then remaining dependencies
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt

# 2. Pre-download AI models into instance/models/ (for offline demos)
python scripts/download_models.py

# 3. Initialize database & optionally load clearly-labelled demo data
flask --app run init-db
flask --app run seed-demo --reset   # optional: creates demo accounts & real AI matches

# Or create your own admin account:
flask --app run create-admin --email admin@youruni.edu --name "Campus Admin"

# 4. Run the application
python run.py
```

Open `http://127.0.0.1:5000`.

### Demo Credentials (if `seed-demo` was run)
- **Admin**: `admin@campusfind.demo` / `DemoPass123`
- **Student**: `ayesha@campusfind.demo` / `DemoPass123`

---

## Project Structure

```
campusfind-ai/
├── run.py                      # Entry point
├── config.py                   # Security, upload, AI weights & calibration config
├── requirements.txt
├── app/
│   ├── __init__.py             # App factory, blueprints, CSP & security headers
│   ├── cli.py                  # init-db, create-admin, rebuild-embeddings, seed-demo
│   ├── database/               # schema.sql, connection.py, repositories/
│   ├── ai/                     # model_registry, text_encoder, image_encoder, scoring, assistant/
│   ├── services/               # Business logic (auth, items, matching, claims, rewards, assistant)
│   ├── routes/                 # Flask blueprints (public, auth, student, items, matches, claims, map, assistant, admin)
│   ├── data/                   # campus.json, categories.json, faq.json
│   ├── templates/              # Jinja2 layouts, macros, student & admin views
│   └── static/                 # Emerald/neon dark & light CSS, vanilla JS, local vendor libs
├── scripts/                    # download_models.py, calibrate.py
└── tests/                      # pytest suite (auth, security, AI scoring, end-to-end workflows)
```

---

## Running Tests

```bash
pytest -v
```
