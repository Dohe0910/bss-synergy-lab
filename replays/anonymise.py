"""Removes player names from a Pokémon Showdown replay before it is saved.

    from anonymise import anonymise_replay
    clean = anonymise_replay(replay_json)

Same rules as server/live_bot.py: both players' usernames become "Player 1" / "Player 2" in the lines that carry names (player,
title, win, tie, inactive, message and similar); chat, spectator join/leave, html and raw lines are dropped; every other field
of the replay is thrown away (an allow-list), so a field nobody thought of cannot leak a name. Moves, Pokémon and results stay."""
import re

DROP = {"c", "c:", "chat", "j", "l", "n", "raw", "html", "uhtml", "uhtmlchange", "chatmsg", "chatmsg-raw", "join", "leave", "popup"}
HAS_NAMES = {"player", "title", "win", "tie", "inactive", "inactiveoff", "-message", "rated", "message"}
KEEP = ("id", "format", "formatid", "uploadtime", "rating")
LABEL = {"p1": "Player 1", "p2": "Player 2"}


def swap(text, mapping):
    """Replaces each name (whole words only, any capitalisation) by its label, longest names first."""
    for name in sorted(mapping, key=len, reverse=True):
        if name:
            text = re.sub(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", mapping[name], text, flags=re.IGNORECASE)
    return text


def anonymise_replay(rep):
    log = rep.get("log") or ""
    mapping = {}
    for line in log.split("\n"):                      # the names, as the log itself spells them
        p = line.split("|")
        if len(p) > 3 and p[1] == "player" and p[2] in LABEL and p[3]:
            mapping[p[3]] = LABEL[p[2]]
    top = rep.get("players")                           # the same names as the replay list gives them (may differ in case)
    if isinstance(top, str):
        top = top.split(",")
    for i, n in enumerate(top or []):
        n = str(n).lstrip("!").strip()
        if n and n not in mapping:
            mapping[n] = LABEL.get("p%d" % (i + 1), "Player")
    for key, side in (("p1", "p1"), ("p2", "p2")):
        if isinstance(rep.get(key), str) and rep[key] and rep[key] not in mapping:
            mapping[rep[key]] = LABEL[side]
    out_lines = []
    for line in log.split("\n"):
        kind = line.split("|")[1] if line.count("|") >= 1 else ""
        if kind in DROP:
            continue
        out_lines.append(swap(line, mapping) if kind in HAS_NAMES else line)
    clean = {k: rep[k] for k in KEEP if k in rep}
    clean["players"] = ["Player 1", "Player 2"]
    clean["log"] = "\n".join(out_lines)
    inp = rep.get("inputLog") or rep.get("inputlog")
    if isinstance(inp, str):                           # only the ">player pN {...name...}" lines carry names
        clean["inputLog"] = "\n".join(swap(l, mapping) if l.startswith(">player") else l for l in inp.split("\n"))
    return clean
