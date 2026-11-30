"""One Foul Play bot for local self-play.

Two of these play each other on a local Pokemon Showdown server: a challenger and an acceptor.
Before each game the challenger PMs "GAME <n>"; both bots load their team for game n from the
games file, the acceptor replies "READY <n>", and the challenger issues the challenge. Keying
every game by number keeps the two bots in step even after a restart.

Each bot:
  * plays with the evaluation weights given in --weights (passed to poke-engine via env var)
  * searches a fixed number of MCTS iterations per decision (--iterations), so strength does
    not depend on CPU load
  * logs, at every decision, the engine's feature vector for the position from its own side,
    so the evaluation weights can later be fitted to game outcomes
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import time
from copy import deepcopy

ap = argparse.ArgumentParser()
ap.add_argument("--name", required=True)
ap.add_argument("--role", choices=["challenger", "acceptor"], required=True)
ap.add_argument("--opponent", required=True)
ap.add_argument("--games", required=True, help="JSON lines with only this bot's own teams: {g, team}")
ap.add_argument("--start", type=int, default=0, help="first game index to play")
ap.add_argument("--end", type=int, default=None, help="stop before this game index")
ap.add_argument("--weights", default="", help="POKE_ENGINE_WEIGHTS string")
ap.add_argument("--iterations", type=int, default=0, help="MCTS iterations per decision (0 = time based)")
ap.add_argument("--search-ms", type=int, default=100)
ap.add_argument("--out", required=True, help="append one JSON line per finished game")
ap.add_argument("--fp-dir", default=os.path.join(os.path.dirname(__file__), "..", "foul-play"))
ap.add_argument("--uri", default="ws://localhost:8000/showdown/websocket")
ap.add_argument("--format", default="gen9championsbssregmc")
ap.add_argument("--log-positions", type=int, default=0)
ap.add_argument("--engine-site", default="", help="directory holding this version's compiled poke_engine")
ap.add_argument("--decision-logs", default="", help="directory for one Foul Play INFO log per game")
ap.add_argument("--sync-dir", required=True, help="directory shared by the two bots of a pair")
args = ap.parse_args()
args.games = os.path.abspath(args.games)
args.out = os.path.abspath(args.out)
args.sync_dir = os.path.abspath(args.sync_dir)
os.makedirs(args.sync_dir, exist_ok=True)

# must be set before poke_engine is imported (and inherited by search worker processes)
if args.engine_site:
    args.engine_site = os.path.abspath(args.engine_site)
    sys.path.insert(0, args.engine_site)
    os.environ["PYTHONPATH"] = args.engine_site + os.pathsep + os.environ.get("PYTHONPATH", "")
if args.decision_logs:
    args.decision_logs = os.path.abspath(args.decision_logs)
    os.makedirs(args.decision_logs, exist_ok=True)
os.environ["POKE_ENGINE_WEIGHTS"] = args.weights
os.environ["FP_MCTS_ITERATIONS"] = str(args.iterations)

FP_DIR = os.path.abspath(args.fp_dir)
sys.path.insert(0, FP_DIR)
os.chdir(FP_DIR)

sys.argv = [
    "run.py",
    "--websocket-uri", args.uri,
    "--ps-username", args.name,
    "--bot-mode", "challenge_user" if args.role == "challenger" else "accept_challenge",
    "--user-to-challenge", args.opponent,
    "--pokemon-format", args.format,
    "--search-time-ms", str(args.search_ms),
    "--log-level", os.environ.get("BOT_LOG_LEVEL", "WARNING"),
]

import poke_engine  # noqa: E402
from fp.config import FoulPlayConfig, init_logging  # noqa: E402
from fp.data.mods.apply_mods import apply_mods  # noqa: E402
from fp.teams.team_converter import export_to_packed, export_to_dict  # noqa: E402
from fp.websocket_client import PSWebsocketClient  # noqa: E402
from fp.search.poke_engine_helpers import battle_to_poke_engine_state  # noqa: E402
import fp.run_battle as run_battle  # noqa: E402

FoulPlayConfig.configure()
init_logging(FoulPlayConfig.log_level, False)
apply_mods(FoulPlayConfig.format_spec)
log = logging.getLogger("bot")
log.setLevel(logging.INFO)


def to_id(s):
    return "".join(c for c in s.lower() if c.isalnum())


# ---------------------------------------------------------------- local login
async def local_login(self):
    await self.get_id_and_challstr()
    await self.send_message("", [f"/trn {self.username},0,"])
    while True:
        msg = await self.receive_message()
        for line in msg.split("\n"):
            if line.startswith("|updateuser|") and to_id(line.split("|")[2]) == to_id(self.username):
                return to_id(self.username)


PSWebsocketClient.login = local_login

# Remember the battle room we are in, so a game Foul Play crashes in can be forfeited.
CURRENT_ROOM = {"id": None}
CURRENT_GAME = {"g": None}
_orig_recv = PSWebsocketClient.receive_message


async def sniff_recv(self):
    msg = await _orig_recv(self)
    if msg.startswith(">battle-"):
        CURRENT_ROOM["id"] = msg.split("\n", 1)[0][1:].strip()
    return msg


PSWebsocketClient.receive_message = sniff_recv


def mark_void(g, reason):
    """Games either bot crashed in are excluded from every result (file shared by the pair)."""
    with open(os.path.join(os.path.dirname(args.out), "void.txt"), "a") as f:
        f.write(json.dumps({"g": g, "bot": args.name, "reason": reason[:300]}) + "\n")


async def forfeit_current(client):
    room = CURRENT_ROOM["id"]
    if not room:
        return
    await client.send_message(room, ["/forfeit"])
    deadline = time.time() + 15
    while time.time() < deadline:  # drain until the room reports the end of the battle
        try:
            msg = await recv(client, 3)
        except asyncio.TimeoutError:
            continue
        if msg.startswith(">" + room) and "|win|" in msg:
            break
    await client.send_message("", [f"/leave {room}"])


# ---------------------------------------------------------------- position logging
POSITIONS = []
THINK = {"s": 0.0, "n": 0}
_orig_pick = run_battle.async_pick_move


async def logged_pick(battle):
    # test hook: simulate a Foul Play crash in a chosen game to exercise the void/forfeit path
    if os.environ.get("BOT_TEST_CRASH_GAME") == str(CURRENT_GAME["g"]) and battle.turn >= 2:
        raise RuntimeError("test crash")
    if args.log_positions and not battle.team_preview:
        try:
            b = deepcopy(battle)
            b.user.update_from_request_json(b.request_json)
            sampled = b.mode.prepare_battles(b, 1)[0][0]
            feats = poke_engine.evaluate_state_features(battle_to_poke_engine_state(sampled))
            POSITIONS.append({"turn": battle.turn, "f": [round(v, 4) for _, v in feats]})
        except Exception as e:  # never let logging break a game
            log.debug(f"feature logging failed: {e}")
    try:
        def _desc(side):
            a = side.active
            return f"{a.name} {round(100 * a.hp / max(1, a.max_hp))}%" if a else "-"
        log.info(f"== DECISION turn={battle.turn} preview={int(bool(battle.team_preview))} "
                 f"me: {_desc(battle.user)} | opp: {_desc(battle.opponent)}")
    except Exception:
        pass
    t0 = time.time()
    try:
        return await _orig_pick(battle)
    finally:
        THINK["s"] += time.time() - t0
        THINK["n"] += 1


run_battle.async_pick_move = logged_pick


# ---------------------------------------------------------------- PM sync helpers
def pms(msg):
    """Yield (sender_id, text) for every PM in a websocket message."""
    for line in msg.split("\n"):
        parts = line.split("|")
        if len(parts) >= 5 and parts[1] == "pm":
            yield to_id(parts[2]), "|".join(parts[4:])


async def recv(client, timeout):
    return await asyncio.wait_for(client.receive_message(), timeout=timeout)


def load_games(path):
    games = {}
    with open(path) as f:
        for line in f:
            g = json.loads(line)
            games[g["g"]] = g
    return games


# Sync through files in --sync-dir: unregistered Showdown users cannot send private messages.
def _write(name, value):
    tmp = os.path.join(args.sync_dir, name + ".tmp")
    with open(tmp, "w") as f:
        f.write(str(value))
    os.replace(tmp, os.path.join(args.sync_dir, name))


def _read(name):
    try:
        with open(os.path.join(args.sync_dir, name)) as f:
            return f.read().strip()
    except FileNotFoundError:
        return None


async def challenger_sync(client, g):
    """Announce game g, wait until the acceptor has loaded its team, then challenge."""
    _write("game", g)
    deadline = time.time() + 300
    while time.time() < deadline:
        if _read("ready") == str(g):
            await client.challenge_user(to_id(args.opponent), args.format)
            return
        await asyncio.sleep(0.1)
    raise TimeoutError(f"opponent never became ready for game {g}")


async def acceptor_sync(client, games, last_g):
    """Wait for a new game number, load that team, mark ready, accept the challenge."""
    opp = to_id(args.opponent)
    deadline = time.time() + 900
    while True:
        if time.time() > deadline:
            raise TimeoutError("no new game announced")
        v = _read("game")
        if v == "DONE":
            return None
        if v is not None and v != str(last_g):
            g = int(v)
            break
        await asyncio.sleep(0.1)
    await client.update_team(export_to_packed(games[g]["team"]))
    await asyncio.sleep(0.2)
    _write("ready", g)
    while time.time() < deadline:
        try:
            msg = await recv(client, 5)
        except asyncio.TimeoutError:
            continue
        for sender, text in pms(msg):
            if sender == opp and text.strip().startswith("/challenge"):
                await client.send_message("", [f"/accept {opp}"])
                return g
    raise TimeoutError("no challenge received")


# ---------------------------------------------------------------- main loop
async def main():
    games = load_games(args.games)
    order = sorted(k for k in games if k >= args.start and (args.end is None or k < args.end))
    client = await PSWebsocketClient.create(args.name, None, args.uri)
    FoulPlayConfig.user_id = await client.login()
    await client.send_message("", ["/unblockchallenges"])
    log.warning(f"{args.name} logged in as {args.role}; {len(order)} games")

    if args.role == "acceptor":
        last_g = None
        while True:
            g = await acceptor_sync(client, games, last_g)
            if g is None:
                break
            await play(client, g, games[g]["team"])
            last_g = g
    else:
        for g in order:
            team = games[g]["team"]
            await client.update_team(export_to_packed(team))
            await challenger_sync(client, g)
            await play(client, g, team)
        _write("game", "DONE")
    await client.close()


async def play(client, g, export):
    POSITIONS.clear()
    THINK["s"], THINK["n"] = 0.0, 0
    handler = None
    if args.decision_logs:
        handler = logging.FileHandler(os.path.join(args.decision_logs, f"g{g}_{args.name[-1]}.log"), mode="w")
        handler.setLevel(logging.INFO)
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        logging.getLogger().addHandler(handler)
    CURRENT_ROOM["id"] = None
    CURRENT_GAME["g"] = g
    t0 = time.time()
    error = None
    try:
        winner = await run_battle.pokemon_battle(client, args.format, export_to_dict(export))
    except Exception as e:  # a Foul Play bug in an unusual position: void the game, keep going
        error = f"{type(e).__name__}: {e}"
        import traceback
        log.warning(f"{args.name} game {g}: crashed ({error}); forfeiting and voiding\n{traceback.format_exc()}")
        mark_void(g, error)
        winner = None
        try:
            await forfeit_current(client)
        except Exception as e2:
            log.warning(f"forfeit failed: {e2}")
    if handler:
        logging.getLogger().removeHandler(handler)
        handler.close()
    rec = {
        "g": g,
        "think_s": round(THINK["s"], 3),
        "picks": THINK["n"],
        "bot": args.name,
        "role": args.role,
        "weights": args.weights,
        "won": None if winner is None else int(to_id(winner) == to_id(args.name)),
        "winner": winner,
        "error": error,
        "room": CURRENT_ROOM["id"],
        "decisions": len(POSITIONS),
        "seconds": round(time.time() - t0, 1),
        "positions": POSITIONS[:],
    }
    with open(args.out, "a") as f:
        f.write(json.dumps(rec) + "\n")
    log.warning(f"{args.name} game {g}: winner {winner} in {rec['seconds']}s")


asyncio.run(main())
