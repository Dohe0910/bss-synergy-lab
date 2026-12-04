"""What Bocaj says on the real Showdown, in private messages. Three texts, each in its own file next to this one; every file is read
again for each message, so a `git pull` changes the words with no restart, and an empty or missing file switches that message off.

  live-greeting.txt  someone sends the bot a private message while it is free            -> this text
  live-busy.txt      someone challenges it, or writes to it, while it is in a battle     -> this text, and the challenge is
                     turned down (/reject), so nothing stays hanging; said once per person per battle
  live-back.txt      the battle is over and the bot waits for challenges again           -> this text to everybody who was told
                     "busy", but only those who are still online (asked with /cmd userdetails)

Polite by design: one greeting per player per hour, at most PER_HOUR messages in any hour in total (so two bots can never keep
each other talking), nothing in answer to other commands (invites, server notices) and never to the bot's own messages.
Privacy: player names are only held in memory (for the rules above), never printed and never written to disk.
Used by server/live_bot.py; it has no dependency on Foul Play, so it can be tested alone."""
import json
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "live-greeting.txt")
BUSY_FILE = os.path.join(HERE, "live-busy.txt")
BACK_FILE = os.path.join(HERE, "live-back.txt")
COOLDOWN = 3600      # seconds between two greetings to the same player
PER_HOUR = 30        # messages in any hour, to everybody together
MAX_LEN = 300        # Showdown's limit for one message


def uid(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


class Greeter:
    def __init__(self, bot, path=FILE, busy_path=BUSY_FILE, back_path=BACK_FILE, clock=time.time, track_busy=True):
        """track_busy=False (the bot searches the ladder instead of waiting for challenges): it is never "busy"."""
        self.bot = uid(bot)
        self.paths = {"greet": path, "busy": busy_path, "back": back_path}
        self.clock = clock
        self.track_busy = track_busy
        self.available = not track_busy   # True while the bot waits for a challenge
        self.last = {}        # player id -> time of our last greeting or "I'm back" (memory only)
        self.sent = []        # times of our recent messages
        self.told = set()     # players told "busy" during this battle
        self.checking = set() # players we are asking "are you online?" after the battle
        self.refused = 0      # how many messages Showdown refused (shown by live_bot, never with a name)
        self.log = []         # lines for the service log: fixed words and counts, never a name

    def text(self, kind="greet"):
        try:
            with open(self.paths[kind], encoding="utf-8") as f:
                return " ".join(f.read().split())[:MAX_LEN]     # one single line, one single message
        except OSError:
            return ""

    def take_log(self):
        out, self.log = self.log, []
        return out

    def _room_in_the_hour(self, now):
        self.sent = [t for t in self.sent if now - t < 3600]
        return len(self.sent) < PER_HOUR

    # ---- the bot's state, called by live_bot.py -------------------------------------------------------------------------
    def ready(self):
        """The battle is over and the bot waits for challenges again. Returns the commands to send: one online check for each
        player who was told "busy" (their answers come back through replies())."""
        if not self.track_busy:
            return []
        self.available = True
        self.checking = set(self.told) if self.text("back") else set()
        self.told = set()
        return ["/cmd userdetails " + u for u in sorted(self.checking)]

    def busy_now(self):
        """A challenge was accepted: a battle starts."""
        if not self.track_busy:
            return
        self.available = False
        self.told, self.checking = set(), set()

    # ---- what arrives ---------------------------------------------------------------------------------------------------
    def replies(self, frame):
        """One websocket message in; the commands to send back out (each is sent as "|" + command)."""
        out = []
        if "|queryresponse|userdetails|" in frame:
            for line in frame.split("\n"):
                p = line.split("|", 3)
                if len(p) < 4 or p[1] != "queryresponse" or p[2] != "userdetails":
                    continue
                try:
                    data = json.loads(p[3])
                except ValueError:
                    continue
                u = uid(data.get("userid") or data.get("id") or "")
                if u not in self.checking:
                    continue                                   # not one of ours (for example the start-up avatar check)
                self.checking.discard(u)
                text = self.text("back")
                if isinstance(data.get("rooms"), dict) and text:   # "rooms": false means the player is not online
                    self.last[u] = self.clock()                # the "I'm back" counts as the greeting for the next hour
                    out.append("/pm %s, %s" % (u, text))
                    self.log.append("told a waiting player we are back")
                else:
                    self.log.append("a waiting player is offline: not told")
        if "|pm|" not in frame:
            return out
        for line in frame.split("\n"):
            p = line.split("|", 4)
            if len(p) < 5 or p[1] != "pm":
                continue
            sender, receiver, text = uid(p[2]), uid(p[3]), p[4]
            if sender == self.bot:
                # Showdown reports a refused private message as a "/error ..." line from the bot to the player
                if text.startswith("/error") and re.search(r"internet provider|can't speak|cannot speak|muted|locked", text, re.I):
                    self.refused += 1
                continue
            if receiver != self.bot or not sender:
                continue                                       # not for us, or a server notice
            challenge = text.startswith("/challenge")
            if text.startswith("/") and not challenge:
                continue                                       # other commands: invites, cancelled challenges, notices
            now = self.clock()
            if not self.available:                             # in a battle
                busy = self.text("busy")
                if not busy:
                    continue
                if sender in self.told:
                    if challenge:
                        out.append("/reject " + sender)        # told already: only clear the new challenge away
                    continue
                if not self._room_in_the_hour(now):
                    continue
                self.told.add(sender)
                self.sent.append(now)
                if challenge:
                    out.append("/reject " + sender)
                out.append("/pm %s, %s" % (sender, busy))
                self.log.append("told a player we are busy" + (" and turned the challenge down" if challenge else ""))
                continue
            if challenge:
                continue                                       # free: Foul Play accepts it
            reply = self.text("greet")
            if not reply:
                continue
            if now - self.last.get(sender, -COOLDOWN) < COOLDOWN or not self._room_in_the_hour(now):
                continue
            if len(self.last) > 5000:
                self.last = {k: t for k, t in self.last.items() if now - t < COOLDOWN}
            self.last[sender] = now
            self.sent.append(now)
            out.append("/pm %s, %s" % (sender, reply))
            self.log.append("answered a private message with the greeting")
        return out
