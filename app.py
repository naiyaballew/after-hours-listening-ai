#!/usr/bin/env python3
"""
app.py — The web app. Ties together the dashboard, the recommender, and the verifier
into one shareable page, deployable free on Streamlit Community Cloud.

How the pieces connect (the whole project in one place):
  profile.json   -> your real listening fingerprint (built from the Apple Music export)
  recommend.py   -> builds the grounded prompt + parses Claude's reply  (we import its functions)
  verify.py      -> checks each track against MusicBrainz                (we import its function)
  this file      -> the user interface + the secure API call

Why this is a *backend* app and not a plain web page:
  Your Anthropic API key must stay secret. In a Streamlit app the key lives server-side
  (in st.secrets) and is never sent to the visitor's browser.
"""

import json
import html as _html
import streamlit as st
from anthropic import Anthropic

# Engine, imported from the CLI script so web + command line behave identically.
from recommend import build_system_prompt, build_user_prompt, parse_playlist
from verify import verify_playlist

st.set_page_config(page_title="After Hours — My Listening AI", layout="wide")


@st.cache_data
def load_profile():
    with open("profile.json") as f:
        return json.load(f)


@st.cache_data
def load_dashboard_html():
    try:
        with open("listening-dashboard.html") as f:
            return f.read()
    except FileNotFoundError:
        return None


profile = load_profile()


# ---- The secure API call. Key comes from st.secrets, never from the browser. ----
def get_recommendations(request, count, model):
    client = Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
    resp = client.messages.create(
        model=model,
        max_tokens=2000,
        system=build_system_prompt(profile, count),
        messages=[{"role": "user", "content": build_user_prompt(request)}],
    )
    return parse_playlist(resp.content[0].text)


def esc(t):
    return _html.escape(str(t if t is not None else ""))


# ============================ THEME (matches the dashboard) ============================
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,400;0,9..144,500;0,9..144,600;1,9..144,500&family=Hanken+Grotesk:wght@400;500;600;700&family=Space+Mono:wght@400;700&display=swap');
:root{
  --night:#14111F; --dusk:#221C36; --panel:#2A2440; --amber:#F4A259;
  --rose:#E96A8B; --mist:#9D96B8; --cream:#F3EEE7; --line:rgba(157,150,184,.16);
}
html, body, .stApp, [class*="st-"], p, div, span, label, input, textarea, select, button, li {
  font-family:'Hanken Grotesk', system-ui, sans-serif;
}
.stApp{ background:var(--night); color:var(--cream); }
h1, h2, h3, h4 { font-family:'Fraunces', serif !important; color:var(--cream); }

.ah-eyebrow{ font-family:'Space Mono', monospace; font-size:12px; letter-spacing:.22em;
  text-transform:uppercase; color:var(--mist); }
.ah-title{ font-family:'Fraunces', serif; font-weight:600; font-size:clamp(40px,7vw,72px);
  line-height:.95; letter-spacing:-.02em; color:var(--cream); margin:6px 0 12px; }
.ah-title em{ font-style:italic; color:var(--amber); }
.ah-sub{ color:var(--mist); font-size:16px; max-width:62ch; margin-bottom:8px; }

.stTabs [data-baseweb="tab-list"]{ gap:10px; border-bottom:1px solid var(--line); }
.stTabs [data-baseweb="tab"]{ font-family:'Space Mono', monospace; letter-spacing:.04em; color:var(--mist); }
.stTabs [aria-selected="true"]{ color:var(--amber); }

.ah-pl-title{ font-family:'Fraunces', serif; font-weight:600; font-size:30px;
  color:var(--cream); margin:22px 0 6px; }
.ah-note{ background:var(--dusk); border-left:3px solid var(--amber); border-radius:8px;
  padding:12px 16px; color:var(--cream); font-size:15px; margin-bottom:18px; }

.ah-song{ padding:14px 0; border-bottom:1px solid var(--line); }
.ah-song-title{ font-family:'Fraunces', serif; font-weight:500; font-size:19px; color:var(--cream); }
.ah-tags{ margin:6px 0 5px; display:flex; gap:16px; align-items:center; flex-wrap:wrap; }
.ah-tag{ font-family:'Space Mono', monospace; font-size:11px; letter-spacing:.12em;
  text-transform:uppercase; color:var(--mist); }
.ah-badge{ font-family:'Space Mono', monospace; font-size:11px; letter-spacing:.08em; text-transform:uppercase; }
a.ah-ok{ color:var(--amber); text-decoration:underline; text-underline-offset:3px; }
.ah-no{ color:var(--rose); }
.ah-reason{ color:var(--mist); font-size:14px; line-height:1.55; }

.ah-summary{ font-family:'Space Mono', monospace; font-size:13px; letter-spacing:.06em;
  text-transform:uppercase; color:var(--amber); margin-top:20px; }
.ah-flagged{ color:var(--rose); font-size:13px; margin-top:6px; }
</style>
""", unsafe_allow_html=True)


# ============================ HEADER ============================
st.markdown("""
<div class="ah-eyebrow">Apple Music &middot; 2018&ndash;2026 &middot; skip-filtered</div>
<div class="ah-title">After <em>Hours</em></div>
<div class="ah-sub">A playlist AI grounded in eight years of my real listening history.
Type a vibe &mdash; it builds a playlist from my taste, then verifies every track is real.</div>
""", unsafe_allow_html=True)

tab_make, tab_data = st.tabs(["Make a playlist", "My listening data"])

with tab_make:
    col1, col2 = st.columns([3, 1])
    with col1:
        request = st.text_input(
            "What do you want to hear?",
            placeholder="late-night R&B for overthinking   ·   high-energy gym set   ·   something mellower than my top artists",
        )
    with col2:
        count = st.slider("How many songs?", 5, 20, 12)

    verify = st.checkbox("Verify every track is real (MusicBrainz) — adds ~1.5s per track", value=True)
    model = st.selectbox("Model", ["claude-sonnet-4-6", "claude-opus-4-8", "claude-haiku-4-5"], index=0,
                         help="Opus = highest quality / fewer made-up songs; Haiku = cheapest/fastest.")

    if st.button("Generate playlist", type="primary", disabled=not request):
        if "ANTHROPIC_API_KEY" not in st.secrets:
            st.error("No API key configured. Add ANTHROPIC_API_KEY in your app's Secrets settings.")
        else:
            with st.spinner("Building from your taste..."):
                try:
                    playlist = get_recommendations(request, count, model)
                except Exception as e:
                    st.error(f"Something went wrong calling the model: {e}")
                    st.stop()

            if verify:
                with st.spinner("Checking every track against MusicBrainz..."):
                    verify_playlist(playlist, verbose=False)

            st.markdown(f'<div class="ah-pl-title">{esc(playlist.get("playlist_title", "Your playlist"))}</div>',
                        unsafe_allow_html=True)
            if playlist.get("note"):
                st.markdown(f'<div class="ah-note">{esc(playlist["note"])}</div>', unsafe_allow_html=True)

            cards = []
            for s in playlist.get("songs", []):
                tag = "from your history" if s.get("from_history") else "discovery"
                if s.get("verified") is True:
                    badge = f'<a class="ah-badge ah-ok" href="{esc(s.get("mb_url"))}" target="_blank">verified</a>'
                elif s.get("verified") is False:
                    badge = '<span class="ah-badge ah-no">unverified</span>'
                else:
                    badge = ""
                cards.append(
                    f'<div class="ah-song">'
                    f'<div class="ah-song-title">{esc(s.get("artist"))} &mdash; {esc(s.get("title"))}</div>'
                    f'<div class="ah-tags"><span class="ah-tag">{tag}</span>{badge}</div>'
                    f'<div class="ah-reason">{esc(s.get("reason", ""))}</div>'
                    f'</div>'
                )
            st.markdown("".join(cards), unsafe_allow_html=True)

            if verify:
                vs = playlist["verification_summary"]
                st.markdown(f'<div class="ah-summary">{vs["verified"]}/{vs["total"]} tracks verified as real</div>',
                            unsafe_allow_html=True)
                if vs["unverified"]:
                    st.markdown('<div class="ah-flagged">Couldn\'t confirm (may be misnamed, very new, or '
                                'invented): ' + esc("; ".join(vs["unverified_tracks"])) + '</div>',
                                unsafe_allow_html=True)

with tab_data:
    html = load_dashboard_html()
    if html:
        st.components.v1.html(html, height=2400, scrolling=True)
    else:
        st.markdown('<div class="ah-sub">Dashboard file not found. Make sure '
                    'listening-dashboard.html is in the project folder.</div>', unsafe_allow_html=True)
