"""Bocaj's answer to private messages on the real Showdown: when a player sends the bot a private message, it sends back ONE
message, the text in server/live-greeting.txt (an empty or missing file switches this off). The file is read again for every
reply, so a `git pull` changes the text with no restart.

Polite by design: one reply per player per hour and at most PER_HOUR replies in any hour in total (so two bots can never keep
each other talking), nothing in answer to commands (challenges, invites, server notices) and never to the bot's own messages.
Privacy: the player's name is only held in memory to enforce the one-an-hour rule, never printed, never written to disk.
Used by server/live_bot.py; no dependency on Foul Play, so it can be tested alone."""
import os
import re
import time

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "live-greeting.txt")
COOLDOWN = 3600      # seconds between two replies to the same player
PER_HOUR = 30        # replies in any hour, to everybody together
MAX_LEN = 300        # Showdown's limit for one message


def uid(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


class Greeter:
    def __init__(self, bot, path=FILE, clock=time.time):
        self.bot = uid(bot)
        self.path = path
        self.clock = clock
        self.last = {}        # player id -> time of our last reply (memory only)
        self.sent = []        # times of our recent replies
        self.refused = 0      # how many replies Showdown refused (shown by live_bot, never with a name)

    def text(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                return " ".join(f.read().split())[:MAX_LEN]     # one single line, one single message
        except OSError:
            return ""

    def replies(self, frame):
        """One websocket message in; the list of (player id, text) to send back as private messages out."""
        out = []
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
            if receiver != self.bot or not sender or text.startswith("/"):
                continue                                       # not for us, a server notice, or a command
            reply = self.text()
            if not reply:
                continue
            now = self.clock()
            self.sent = [t for t in self.sent if now - t < 3600]
            if now - self.last.get(sender, -COOLDOWN) < COOLDOWN or len(self.sent) >= PER_HOUR:
                continue
            if len(self.last) > 5000:
                self.last = {k: t for k, t in self.last.items() if now - t < COOLDOWN}
            self.last[sender] = now
            self.sent.append(now)
            out.append((sender, reply))
        return out
