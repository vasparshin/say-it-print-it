#!/usr/bin/env python3
"""Render the demo narration to audio with ElevenLabs.

Reads the narration out of script.md rather than taking it as an argument,
so the script that gets spoken is always the script that is written down --
there is no second copy to drift.

    narrate.py                      # -> narration.mp3
    narrate.py --out /tmp/vo.mp3
    narrate.py --print-only         # show the extracted text, call nothing

Needs ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID:
    eval "$(~/bin/secrets-env --export)"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
API = "https://api.elevenlabs.io/v1/text-to-speech"


def narration(md: Path) -> str:
    """The blockquoted lines under '## Narration', joined into speech.

    Only the blockquote is spoken. Everything else in the file -- the timing
    table, the notes -- is direction for whoever assembles the video, and
    would be nonsense read aloud.
    """
    text = md.read_text()
    section = text.split("## Narration", 1)
    if len(section) < 2:
        sys.exit("script.md has no '## Narration' section")
    body = section[1].split("---", 1)[0]
    lines = [
        ln.lstrip(">").strip()
        for ln in body.splitlines()
        if ln.lstrip().startswith(">")
    ]
    # Blank quoted lines are paragraph breaks; keep them as sentence pauses.
    paragraphs, current = [], []
    for ln in lines:
        if ln:
            current.append(ln)
        elif current:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    spoken = "\n\n".join(paragraphs)
    return re.sub(r"\s+", " ", spoken).replace(" \n\n ", "\n\n").strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", default=str(HERE / "script.md"))
    ap.add_argument("--out", default=str(HERE / "narration.mp3"))
    ap.add_argument("--voice", default=os.environ.get("ELEVENLABS_VOICE_ID"))
    ap.add_argument("--model", default="eleven_multilingual_v2")
    ap.add_argument("--print-only", action="store_true")
    args = ap.parse_args()

    words = narration(Path(args.script))
    n = len(words.split())
    # ~150 words per minute is a measured, non-rushed delivery. The brief is
    # "~1 minute", so anything past ~170 words will overrun and needs cutting
    # in the script, not speeding up in the voice.
    print(f"{n} words, ~{n / 150 * 60:.0f}s at 150 wpm")
    if args.print_only:
        print("\n" + words)
        return 0

    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key or not args.voice:
        sys.exit('missing ELEVENLABS_API_KEY / ELEVENLABS_VOICE_ID '
                 '(run: eval "$(~/bin/secrets-env --export)")')

    payload = json.dumps({
        "text": words,
        "model_id": args.model,
        # Stability high and style low: this is a technical claim, and a
        # performative read undercuts it.
        "voice_settings": {"stability": 0.55, "similarity_boost": 0.8, "style": 0.0},
    }).encode()

    req = urllib.request.Request(
        f"{API}/{args.voice}",
        data=payload,
        headers={"xi-api-key": key, "Content-Type": "application/json",
                 "Accept": "audio/mpeg"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            audio = r.read()
    except urllib.error.HTTPError as e:
        sys.exit(f"ElevenLabs {e.code}: {e.read().decode('utf-8', 'replace')[:400]}")

    out = Path(args.out)
    out.write_bytes(audio)
    print(f"wrote {out} ({len(audio) / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
