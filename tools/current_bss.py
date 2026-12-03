#!/usr/bin/env python3
"""Reads Pokémon Showdown's config/formats.ts (on stdin) and prints the current Champions BSS format:
    <format id><TAB><short name>       e.g.  gen9championsbssregmd<TAB>Regulation M-D
"Current" means a "[Gen 9 Champions] BSS Reg ..." entry that is NOT marked searchShow: false
(Showdown hides past regulations with that flag). Exits 1 if it finds none or more than one, so the
watcher never guesses."""
import re
import sys

text = sys.stdin.read()
# each format is a { ... } object; split on the "name:" lines and look at the text until the next one
parts = re.split(r'\n\s*name:\s*', text)
current = []
for p in parts[1:]:
    m = re.match(r'"(\[Gen 9 Champions\] BSS Reg ([^"]+))"', p)
    if not m:
        continue
    body = re.split(r'\n\s*\},?\s*\n', p, maxsplit=1)[0]
    if re.search(r'searchShow:\s*false', body):
        continue
    if re.search(r'\(Bo3\)|Custom', m.group(1)):
        continue
    current.append((m.group(1), m.group(2).strip()))
if len(current) != 1:
    print(f"expected one current Champions BSS format, found {len(current)}: {[c[0] for c in current]}", file=sys.stderr)
    sys.exit(1)
name, reg = current[0]
fid = re.sub(r'[^a-z0-9]', '', name.lower())   # Showdown's toID
print(f"{fid}\tRegulation {reg}")
