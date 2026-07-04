# 🌙 After Hours — a playlist AI grounded in my real listening history

A Streamlit web app that turns a plain-English request ("late-night R&B for overthinking")
into a personalized playlist, **grounded in 8 years of my own Apple Music data**, then
**verifies every track is real** against the MusicBrainz database.

## What's in here
| File | Job |
|------|-----|
| `app.py` | The web app (UI + secure API call) |
| `recommend.py` | Builds the grounded prompt and parses Claude's reply (also runs as a CLI) |
| `verify.py` | Checks each recommended track against MusicBrainz |
| `profile.json` | My real listening fingerprint (top artists, genres, eras, night-owl pattern) |
| `listening-dashboard.html` | The interactive data dashboard, embedded in the app |

## Run it locally
```bash
pip install -r requirements.txt
# create .streamlit/secrets.toml with one line:  ANTHROPIC_API_KEY = "sk-ant-..."
streamlit run app.py
```

## Deploy a public link (free) — Streamlit Community Cloud
1. Push this folder to a **public GitHub repo**.
2. Go to https://share.streamlit.io → "New app" → pick your repo and `app.py`.
3. In the app's **Settings → Secrets**, paste:
   ```
   ANTHROPIC_API_KEY = "sk-ant-..."
   ```
4. Deploy. You get a public URL like `https://your-app.streamlit.app`.

## Honest limitations
- Grounding reduces but doesn't eliminate made-up songs — that's why verification exists.
- "Unverified" means *couldn't confirm*, not *definitely fake* (MusicBrainz may lack very new tracks).
- Genre data is playlist-derived (approximate), not per-play.
- The 2022–23 dip in the data is likely a sync gap, not reduced listening.
