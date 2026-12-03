#!/usr/bin/env python3
"""Asks the PUBLIC Pokémon Showdown server which Champions BSS regulation players can search for right now.

Every visitor (even a guest) gets the server's format list the moment the connection opens, so this logs in as nobody,
reads that one message and disconnects. No account and no password are used.

    public_formats.py                 prints one line and exits 0:
                                        OK<TAB><format id><TAB>Regulation X   exactly one regulation is open for search
                                        NONE                                   the server lists no Champions BSS format for search
                                        MANY<TAB>name; name                    more than one (the watcher will not guess)
                                      exits 1 (message on stderr) when the server could not be reached or read
    public_formats.py --list          prints every "[Gen 9 Champions]" format the server lists, with where it can be used
    public_formats.py --file F        reads a saved copy of the message instead of connecting (used by the tests)

A format counts as "open for search" when the server's display code has the search bit (2), the same thing as
`searchShow` in Showdown's config/formats.ts. Past regulations stay challengeable but lose that bit."""
import argparse
import asyncio
import re
import sys
import time

URI = "wss://sim3.psim.us/showdown/websocket"


def parse_formats(text):
    """Returns [(name, display_code)] from a message holding the |formats| line."""
    line = next((l for l in text.split("\n") if l.startswith("|formats")), None)
    if line is None:
        raise ValueError("the message has no |formats| line")
    tokens = line.split("|")[2:]            # ['', 'formats...', then sections and formats]
    out, i = [], 0
    while i < len(tokens):
        t = tokens[i]
        if re.fullmatch(r",\d+", t):        # a section header: ",<column>" and then the section's name
            i += 2
            continue
        if "," in t:
            name, code = t.rsplit(",", 1)
            try:
                out.append((name, int(code, 16)))
            except ValueError:
                pass
        i += 1
    if not out:
        raise ValueError("the |formats| line holds no formats")
    return out


def where(code):
    bits = []
    if code & 2:
        bits.append("search")
    if code & 4:
        bits.append("challenge")
    if code & 8:
        bits.append("tournament")
    return "+".join(bits) or "hidden"


def open_bss(formats):
    """Champions BSS regulations that can be searched for (Bo3 and Custom entries ignored)."""
    found = []
    for name, code in formats:
        m = re.fullmatch(r"\[Gen 9 Champions\] BSS Reg ([^\[\]]+)", name)
        if not m or re.search(r"\(Bo3\)|Custom", name) or not code & 2:
            continue
        found.append((name, "Regulation " + m.group(1).strip()))
    return found


async def fetch(uri, seconds):
    import websockets
    end = time.monotonic() + seconds
    async with websockets.connect(uri) as ws:
        while True:
            left = end - time.monotonic()
            if left <= 0:
                raise TimeoutError("no format list within %d seconds" % seconds)
            msg = await asyncio.wait_for(ws.recv(), timeout=left)
            if isinstance(msg, bytes):
                msg = msg.decode("utf-8", "replace")
            if any(l.startswith("|formats") for l in msg.split("\n")):
                return msg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uri", default=URI)
    ap.add_argument("--file")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--seconds", type=int, default=45)
    a = ap.parse_args()
    try:
        text = open(a.file, encoding="utf-8").read() if a.file else asyncio.run(fetch(a.uri, a.seconds))
        formats = parse_formats(text)
    except Exception as e:  # noqa: BLE001 - anything that stops us reading the list means "do not switch"
        print("could not read the public format list: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        sys.exit(1)
    if a.list:
        for name, code in formats:
            if name.startswith("[Gen 9 Champions]"):
                print("%-52s %s" % (name, where(code)))
        return
    found = open_bss(formats)
    if not found:
        print("NONE")
    elif len(found) > 1:
        print("MANY\t" + "; ".join(n for n, _ in found))
    else:
        name, reg = found[0]
        print("OK\t%s\t%s" % (re.sub(r"[^a-z0-9]", "", name.lower()), reg))


if __name__ == "__main__":
    main()
