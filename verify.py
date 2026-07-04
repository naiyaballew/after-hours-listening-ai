#!/usr/bin/env python3
"""
verify.py — Check that recommended tracks are REAL, using the MusicBrainz database.

Networking lessons baked in:
  1. SSL: use httpx (bundles certs) so HTTPS validates on macOS.
  2. Throttling: MusicBrainz hangs up if you open a new connection per request and go too
     fast (you'll see "UNEXPECTED_EOF_WHILE_READING"). So we:
       - reuse ONE connection (keep-alive) for the whole playlist,
       - pause ~1.5s between songs,
       - retry a dropped request a few times with a growing backoff.
  Etiquette: an identifying User-Agent (put your real email below).

Matching is forgiving in the right ways (fetch 25 candidates; ignore "(feat. X)"; match
the primary artist or a substring of the credit) but still requires BOTH title and artist
to match, so a same-titled song by a different artist is rejected.
"""

import re
import sys
import json
import time
import difflib

import httpx

MB_ENDPOINT = "https://musicbrainz.org/ws/2/recording/"
USER_AGENT = "AfterHoursPlaylist/1.0 (your-email@example.com)"  # <- put your real email
TITLE_THRESHOLD = 0.70
ARTIST_THRESHOLD = 0.70
REQUEST_PAUSE = 1.5      # seconds between songs
MAX_RETRIES = 3
SEARCH_LIMIT = 25


def _clean_title(t):
    t = re.sub(r"\(.*?\)|\[.*?\]", "", t or "")
    t = re.sub(r"\bfeat\.?\b.*$", "", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()


def _norm(s):
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower()).strip()


def _similar(a, b):
    return difflib.SequenceMatcher(None, (a or "").lower().strip(), (b or "").lower().strip()).ratio()


def _contains_ok(a, b):
    """
    True only if one title contains the other AND they're close in length.
    This is what stops a short title like "you" from matching "just like you":
    "you" (3 chars) inside "just like you" (13 chars) is only 23% the length, so it fails.
    A real "(feat. X)" case isn't affected because we strip the feat. part *before* this,
    leaving equal-length cores (e.g. "best part" == "best part").
    """
    if not a or not b:
        return False
    if a in b or b in a:
        short, long = (a, b) if len(a) <= len(b) else (b, a)
        return len(short) / len(long) >= 0.6
    return False


def _fetch(client, params):
    """GET via the shared client, retrying on dropped connections with growing backoff."""
    last_err = None
    for attempt in range(MAX_RETRIES):
        try:
            r = client.get(MB_ENDPOINT, params=params)
            r.raise_for_status()
            return r.json(), None
        except Exception as e:
            last_err = str(e)
            time.sleep(1.5 * (attempt + 1))   # 1.5s, 3s, 4.5s
    return None, last_err


def search_track(client, artist, title):
    """Query MusicBrainz using the shared client. Returns (verified, mb_url, detail)."""
    core = _clean_title(title)
    params = {"query": f'recording:"{core}" AND artist:"{artist}"',
              "fmt": "json", "limit": SEARCH_LIMIT}
    data, err = _fetch(client, params)
    if err is not None:
        return False, None, f"lookup error: {err}"

    a_norm, core_norm = _norm(artist), _norm(core)
    for rec in data.get("recordings", []):
        rt = _clean_title(rec.get("title", ""))
        credits = [c.get("name", "") for c in rec.get("artist-credit", []) if isinstance(c, dict)]
        primary = credits[0] if credits else ""
        full_norm, rt_norm = _norm(" ".join(credits)), _norm(rt)

        title_ok = (_similar(rt, core) >= TITLE_THRESHOLD
                    or _contains_ok(core_norm, rt_norm))
        artist_ok = (_similar(primary, artist) >= ARTIST_THRESHOLD
                     or (a_norm and a_norm in full_norm))
        if title_ok and artist_ok:
            return True, f"https://musicbrainz.org/recording/{rec.get('id')}", f"{primary} — {rec.get('title')}"
    return False, None, "no match found"


def verify_playlist(playlist, verbose=True):
    songs = playlist.get("songs", [])
    # ONE reusable connection for the whole playlist (keep-alive) — this is what stops
    # MusicBrainz from dropping us after a couple of requests.
    limits = httpx.Limits(max_keepalive_connections=1, max_connections=1)
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=20, limits=limits) as client:
        for i, s in enumerate(songs):
            verified, url, detail = search_track(client, s.get("artist", ""), s.get("title", ""))
            s["verified"] = verified
            s["mb_url"] = url
            s["verify_detail"] = detail
            if verbose:
                mark = "✓" if verified else f"✗ ({detail})"
                print(f"  [{i+1}/{len(songs)}] {mark}  {s.get('artist')} — {s.get('title')}")
            if i < len(songs) - 1:
                time.sleep(REQUEST_PAUSE)

    unverified = [s for s in songs if not s.get("verified")]
    playlist["verification_summary"] = {
        "total": len(songs),
        "verified": len(songs) - len(unverified),
        "unverified": len(unverified),
        "unverified_tracks": [f"{s.get('artist')} — {s.get('title')}" for s in unverified],
    }
    return playlist


def main():
    if len(sys.argv) > 1:
        with open(sys.argv[1]) as f:
            playlist = json.load(f)
    else:
        playlist = json.load(sys.stdin)
    print(f"\nVerifying {len(playlist.get('songs', []))} tracks against MusicBrainz "
          f"(~1 every 1.5s, please wait)...\n")
    verify_playlist(playlist)
    s = playlist["verification_summary"]
    print(f"\n  {s['verified']}/{s['total']} tracks verified as real.")
    if s["unverified"]:
        print("  Flagged:")
        for t in s["unverified_tracks"]:
            print(f"    - {t}")
    with open("playlist_verified.json", "w") as f:
        json.dump(playlist, f, indent=2)
    print("  Wrote playlist_verified.json")


if __name__ == "__main__":
    main()
