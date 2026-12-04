"""Runs Foul Play's run.py unchanged, but writes down every live battle WITHOUT ANY NAMES: all messages Showdown sends for the
battle, and every message the bot sends back (its choices), plus Foul Play's own reasoning lines.
Per battle, in $LIVE_LOG_DIR: <room>.log (the battle) and <room>.decisions.txt (the bot's reasoning).
Privacy: the opponent's username is replaced by "Opponent" before anything is written; chat messages, spectator joins and leaves,
and html/raw lines are dropped. Only the bot's own name ($LIVE_USER) is kept. Nothing leaves this server.
It also answers private messages, and tells people who challenge it while it is in a battle that it is busy and, when it is free
again, that it is back (the texts in server/live-greeting.txt, live-busy.txt and live-back.txt; server/live_greet.py).
Usage (from foul-play's folder): python live_bot.py <the usual run.py arguments>"""
import logging
import os
import re
import runpy
import sys
import time

sys.path.insert(0, os.getcwd())
sys.path.insert(1, os.path.dirname(os.path.abspath(__file__)))
from fp.websocket_client import PSWebsocketClient  # noqa: E402
from live_greet import Greeter  # noqa: E402

LOG_DIR = os.environ.get("LIVE_LOG_DIR", "live-games")
BOT = os.environ.get("LIVE_USER", "")
os.makedirs(LOG_DIR, exist_ok=True)

DROP = {"c", "c:", "chat", "j", "l", "n", "raw", "html", "uhtml", "uhtmlchange", "chatmsg", "chatmsg-raw", "join", "leave"}
HAS_NAMES = {"player", "title", "win", "tie", "inactive", "inactiveoff", "-message", "rated", "message"}
def _mode():
    a = sys.argv
    return a[a.index("--bot-mode") + 1] if "--bot-mode" in a and a.index("--bot-mode") + 1 < len(a) else "accept_challenge"


# "busy" only means something when the bot waits for challenges (it searches the ladder instead in the other mode)
GREETER = Greeter(BOT, track_busy=_mode() == "accept_challenge")
CURRENT = {"room": None, "done": False}
OPPONENTS = {}   # battle room -> the opponent names seen there


def uid(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def clean(room, text):
    """The message with the opponent's name replaced and names-only lines removed."""
    names = OPPONENTS.setdefault(room, set())
    lines = text.split("\n")
    for line in lines:                       # learn the names first: they come in the room's first message
        p = line.split("|")
        if len(p) > 3 and p[1] == "player" and p[3] and uid(p[3]) != uid(BOT):
            names.add(p[3])
    out = []
    for line in lines:
        p = line.split("|")
        kind = p[1] if len(p) > 1 else ""
        if kind in DROP:
            continue
        if kind in HAS_NAMES:
            line = swap(line, names)
        out.append(line)
    return "\n".join(out)


def swap(text, names):
    """Replace each name (whole words only, any capitalisation) by "Opponent"."""
    for n in sorted(names, key=len, reverse=True):
        text = re.sub(r"(?<![A-Za-z0-9])" + re.escape(n) + r"(?![A-Za-z0-9])", "Opponent", text, flags=re.IGNORECASE)
    return text


def scrub(room, text):
    """Names inside free text (the bot's reasoning lines)."""
    return swap(text, OPPONENTS.get(room, ()))


def _write(name, text):
    try:
        with open(os.path.join(LOG_DIR, name), "a") as f:
            f.write(text if text.endswith("\n") else text + "\n")
    except OSError:
        pass   # recording must never stop a game


class DecisionLog(logging.Handler):
    def emit(self, record):
        room = CURRENT["room"]
        if room:
            _write(room + ".decisions.txt", "%s %s" % (time.strftime("%H:%M:%S"), scrub(room, record.getMessage())))


_h = DecisionLog()
_h.setLevel(logging.INFO)
logging.getLogger().addHandler(_h)

_orig_receive = PSWebsocketClient.receive_message
_orig_send = PSWebsocketClient.send_message


async def receive_message(self):
    msg = await _orig_receive(self)
    if CURRENT["done"]:            # the last battle is over: lines logged between battles are not recorded
        CURRENT["room"], CURRENT["done"] = None, False
    if msg.startswith(">battle-"):
        room = msg.split("\n", 1)[0][1:].strip()
        CURRENT["room"] = room
        _write(room + ".log", clean(room, msg))
        if re.search(r"^\|(win|tie)\|", msg, re.MULTILINE):
            CURRENT["done"] = True
    elif "|pm|" in msg or "|queryresponse|userdetails|" in msg:
        await talk(self, lambda: GREETER.replies(msg))
    return msg


async def talk(self, commands):
    """Sends what live_greet.py decides (private messages, turning a challenge down, online checks). Never stops a game; names
    are never printed. Sent directly on the websocket: Foul Play's own bookkeeping is untouched."""
    try:
        before = GREETER.refused
        for command in commands():
            await self.websocket.send("|" + command)
        for line in GREETER.take_log():
            print("%s %s" % (time.strftime("%H:%M:%S"), line), flush=True)
        if GREETER.refused > before:
            print("%s Showdown refused a private-message reply (an internet-provider or chat restriction on this connection?)"
                  % time.strftime("%H:%M:%S"), flush=True)
    except Exception as e:  # noqa: BLE001
        print("private-message handling skipped: %s" % type(e).__name__, flush=True)


_orig_accept = PSWebsocketClient.accept_challenge


async def accept_challenge(self, battle_format, room_name):
    """Foul Play's wait for a challenge: the bot is free from here until it accepts one."""
    await talk(self, GREETER.ready)
    try:
        return await _orig_accept(self, battle_format, room_name)
    finally:
        GREETER.busy_now()


async def send_message(self, room, message_list):
    if room and room.startswith("battle-") and not (message_list and message_list[0] in ("hf", "gg")):
        _write(room + ".log", "BOT %.3f %s" % (time.time(), "|".join(message_list)))
    return await _orig_send(self, room, message_list)


PSWebsocketClient.receive_message = receive_message
PSWebsocketClient.send_message = send_message
PSWebsocketClient.accept_challenge = accept_challenge
sys.argv[0] = "run.py"
runpy.run_path("run.py", run_name="__main__")
