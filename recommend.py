#!/usr/bin/env python3
"""
recommend.py — Personalized playlist generator grounded in YOUR Apple Music data.

What it does
------------
Takes a plain-English request ("an upbeat playlist for a morning run") and asks the
Claude API to build a playlist. The key idea: we feed Claude a compact summary of your
REAL listening data (profile.json) so the picks sound like *you*, and so the model is
anchored to real artists/songs instead of inventing things.

Why it's built this way (the part you can talk about in your portfolio)
-----------------------------------------------------------------------
1. SEPARATION OF CONCERNS. All the data crunching already happened and got saved to
   profile.json. This script only does two jobs: assemble a prompt, and call the API.
   That makes it easy to read, test, and reuse.
2. GROUNDING / RETRIEVAL. We inject your actual top artists, genres, favorites, and
   night-owl pattern into the system prompt. This is a lightweight form of
   "retrieval-augmented generation": the model answers *from your data*, not from a
   generic notion of good music.
3. STRUCTURED OUTPUT. We ask the model to return strict JSON so the program can parse
   it reliably (and so Phase 5 can verify each track against a music API).
4. HONEST LIMITS. The model can still suggest a song that doesn't exist or misattribute
   a track. We reduce that with grounding + instructions, but we do NOT pretend it's
   solved — Phase 5 verifies every track against a real music database.

Usage
-----
    pip install anthropic
    export ANTHROPIC_API_KEY=sk-ant-...        # your key
    python recommend.py "an upbeat playlist for a morning run"
    python recommend.py "something mellower than my top artists" --count 12
    python recommend.py "late night drive" --dry-run   # prints the prompt, no API call

--dry-run makes NO network call: it just shows you exactly what we'd send to Claude.
Great for understanding the grounding (and for running with no internet / no credits).
"""

import os
import sys
import json
import argparse

PROFILE_PATH = os.path.join(os.path.dirname(__file__), "profile.json")

# Model identifier. Swap as you like:
#   "claude-opus-4-8"   -> highest quality (best for avoiding made-up songs), pricier
#   "claude-sonnet-4-6" -> strong balance of quality/cost  (default)
#   "claude-haiku-4-5"  -> cheapest/fastest, lighter quality
# Pricing changes over time — check https://docs.claude.com for current rates.
MODEL = "claude-sonnet-4-6"


def load_profile(path=PROFILE_PATH):
    """Load the listening fingerprint we built from the Apple Music export."""
    with open(path) as f:
        return json.load(f)


def build_system_prompt(profile, count):
    """
    The system prompt sets the rules and hands the model your real data as context.
    Everything between the lines is what makes the playlist *yours* rather than generic.
    """
    artists = ", ".join(f"{a['artist']}" for a in profile["top_artists"][:15])
    songs = "; ".join(s["song"] for s in profile["top_songs"][:12])
    genres = ", ".join(f"{g['family']} ({g['pct']}%)" for g in profile["genre_families"][:8])
    favs = "; ".join(profile.get("explicit_favorites", [])[:15])
    clock = profile["listening_clock"]["summary"]
    eras = " | ".join(f"{e['year']}: {', '.join(e['top_artists'][:2])}" for e in profile["eras"])
    ride = ", ".join(a["artist"] for a in profile.get("ride_or_die", [])[:5])

    return f"""You are a personal music curator. You build playlists for ONE specific
listener, grounded in their real, documented listening history. Your job is to feel like
a friend who knows their taste deeply — not a generic recommender.

THE LISTENER'S REAL DATA (derived from ~8 years of Apple Music history, skip-filtered):
- Top artists (by completed listens): {artists}
- Most-finished songs: {songs}
- Genre mix: {genres}
- Artists they almost never skip ("ride or die"): {ride}
- Explicitly liked/favorited tracks: {favs}
- Listening rhythm: {clock}
- Taste evolution by year: {eras}

HARD RULES:
1. Recommend ONLY real, well-known songs that actually exist, using each track's STANDARD
   title. Do NOT invent songs, do NOT add "(feat. ...)" tags to titles, and do NOT reach
   for obscure deep cuts you are unsure about. If you are not confident a track is real and
   correctly titled, pick a safer, widely-known song instead. (Every track is checked
   against a music database afterward; anything fake or mis-titled gets flagged, so guessing
   only makes the playlist look worse.)
2. In each "reason", describe ONLY the vibe, mood, and why it fits THIS listener. Do NOT
   state which album a song is from, do NOT name featured artists, and do NOT assert release
   years or chart facts. Those specifics are easy to get wrong — leave them out entirely
   rather than risk stating something false.
3. Ground picks in this listener's world: lean on their actual artists, their genres
   (R&B/Soul and Hip-Hop/Rap especially), and stylistically adjacent artists they'd
   plausibly love. A good playlist mixes ~50% artists/songs tied to their history with
   ~50% fresh-but-adjacent discovery, unless the request says otherwise.
4. Honor the request's mood, energy, and use-case above all. If the request conflicts
   with their usual taste (e.g. a morning workout when they're a night-owl R&B listener),
   adapt honestly and say so in the "note".
5. Return EXACTLY {count} songs.

OUTPUT FORMAT — return ONLY valid JSON, no markdown, no preamble:
{{
  "playlist_title": "a short evocative title",
  "note": "1-2 sentences on how you tailored this to them, incl. any honest caveat",
  "songs": [
    {{"artist": "Artist Name", "title": "Song Title",
      "reason": "why it fits THEM — vibe and mood only, no album names or featured artists",
      "from_history": true/false}}
  ]
}}
"from_history" = true if the artist appears in their documented listening, false if it's
a discovery pick."""


def build_user_prompt(request):
    return f'Build me a playlist for this request:\n\n"{request}"'


def call_claude(system_prompt, user_prompt, model):
    """Make the actual API call. Imported lazily so --dry-run works with no SDK installed."""
    try:
        from anthropic import Anthropic
    except ImportError:
        sys.exit("The 'anthropic' package isn't installed. Run:  pip install anthropic")

    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set your API key first:  export ANTHROPIC_API_KEY=sk-ant-...")

    client = Anthropic()  # reads ANTHROPIC_API_KEY from the environment
    resp = client.messages.create(
        model=model,
        max_tokens=2000,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )
    # The text we want is in the first content block.
    return resp.content[0].text


def parse_playlist(text):
    """
    The model is told to return pure JSON, but models sometimes wrap it in ```json fences
    or add a stray sentence. We strip fences and grab the JSON object defensively.
    """
    t = text.strip()
    if t.startswith("```"):
        t = t.split("```", 2)[1]
        if t.startswith("json"):
            t = t[4:]
        t = t.strip()
    # Fall back to slicing between the first { and last } if needed.
    if not t.startswith("{"):
        start, end = t.find("{"), t.rfind("}")
        if start != -1 and end != -1:
            t = t[start:end + 1]
    return json.loads(t)


def pretty_print(playlist):
    print()
    print("  " + playlist.get("playlist_title", "Your Playlist"))
    print("  " + "-" * len(playlist.get("playlist_title", "Your Playlist")))
    note = playlist.get("note", "")
    if note:
        print(f"  {note}\n")
    for i, s in enumerate(playlist.get("songs", []), 1):
        tag = "★ from your history" if s.get("from_history") else "✧ discovery"
        print(f"  {i:>2}. {s['artist']} — {s['title']}   [{tag}]")
        if s.get("reason"):
            print(f"      {s['reason']}")
    print()


def main():
    ap = argparse.ArgumentParser(description="Generate a playlist grounded in your listening data.")
    ap.add_argument("request", help='plain-English request, e.g. "upbeat morning run playlist"')
    ap.add_argument("--count", type=int, default=15, help="number of songs (default 15)")
    ap.add_argument("--model", default=MODEL, help="Claude model id")
    ap.add_argument("--dry-run", action="store_true", help="print the prompt without calling the API")
    ap.add_argument("--json", action="store_true", help="print raw JSON instead of pretty text")
    args = ap.parse_args()

    profile = load_profile()
    system_prompt = build_system_prompt(profile, args.count)
    user_prompt = build_user_prompt(args.request)

    if args.dry_run:
        print("=== SYSTEM PROMPT (the grounding) ===\n")
        print(system_prompt)
        print("\n=== USER PROMPT ===\n")
        print(user_prompt)
        return

    raw = call_claude(system_prompt, user_prompt, args.model)
    try:
        playlist = parse_playlist(raw)
    except json.JSONDecodeError:
        print("Could not parse the model's response as JSON. Raw output:\n")
        print(raw)
        return

    if args.json:
        print(json.dumps(playlist, indent=2))
    else:
        pretty_print(playlist)


if __name__ == "__main__":
    main()
