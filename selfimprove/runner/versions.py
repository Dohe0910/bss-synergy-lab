"""Versions of the bot: each is a git commit of bot/ with its own checkout and engine build.

    versions/<name>/code   git worktree of bot/ at that commit (foul-play/ + poke-engine/)
    versions/<name>/site   the compiled poke_engine Python module for that code

Builds share one cargo target directory so only changed crates recompile.
"""

import os
import shutil
import subprocess
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BOT = os.path.join(ROOT, "bot")
VERSIONS = os.path.join(ROOT, "versions")
VENV = os.path.join(ROOT, "venv")
CARGO_TARGET = os.path.join(ROOT, "cargo-target")
ENGINE_FEATURES = ["--features", "poke-engine/bss", "--no-default-features"]


def git(*args, cwd=BOT, check=True):
    return subprocess.run(["git", "-c", "user.name=selfplay", "-c", "user.email=selfplay@local", *args],
                          cwd=cwd, check=check, capture_output=True, text=True).stdout.strip()


def paths(name):
    d = os.path.join(VERSIONS, name)
    return {"dir": d, "code": os.path.join(d, "code"), "site": os.path.join(d, "site"),
            "fp": os.path.join(d, "code", "foul-play")}


def checkout(name, ref, branch=None):
    """Create versions/<name>/code at ref. With branch, the worktree is on a new branch (editable)."""
    p = paths(name)
    if os.path.exists(p["code"]):
        return p
    os.makedirs(p["dir"], exist_ok=True)
    if branch:
        git("worktree", "add", "-b", branch, p["code"], ref)
    else:
        git("worktree", "add", "--detach", p["code"], ref)
    link_shared_data(p)
    return p


SHARED = os.path.join(ROOT, "shared_data")


def link_shared_data(p):
    """Opponent-knowledge data (usage stats, common sets) is shared by every version and not editable."""
    data = os.path.join(p["fp"], "fp", "data")
    for d in ("smogon_stats_cache", "pkmn_sets_cache"):
        dst = os.path.join(data, d)
        if os.path.islink(dst):
            continue
        shutil.rmtree(dst, ignore_errors=True)
        os.symlink(os.path.join(SHARED, d), dst)


def build(name, log_path=None):
    """Compile the engine of versions/<name>/code into versions/<name>/site. Returns (ok, log)."""
    p = paths(name)
    env = dict(os.environ, CARGO_TARGET_DIR=CARGO_TARGET, PATH=f"{VENV}/bin:" + os.environ["PATH"])
    t0 = time.time()
    wheels = os.path.join(p["dir"], "wheels")
    shutil.rmtree(wheels, ignore_errors=True)
    r = subprocess.run(
        [f"{VENV}/bin/maturin", "build", "--release", "-q", "-m",
         os.path.join(p["code"], "poke-engine", "poke-engine-py", "Cargo.toml"), *ENGINE_FEATURES,
         "-o", wheels],
        env=env, capture_output=True, text=True)
    log = r.stdout + r.stderr
    if r.returncode == 0:
        shutil.rmtree(p["site"], ignore_errors=True)
        whl = [f for f in os.listdir(wheels) if f.endswith(".whl")][0]
        r2 = subprocess.run([f"{VENV}/bin/pip", "install", "-q", "--no-deps", "--target", p["site"],
                             os.path.join(wheels, whl)], capture_output=True, text=True)
        log += r2.stdout + r2.stderr
        ok = r2.returncode == 0
    else:
        ok = False
    log += f"\nbuild {'ok' if ok else 'FAILED'} in {time.time() - t0:.0f}s\n"
    if log_path:
        with open(log_path, "w") as f:
            f.write(log)
    return ok, log


def remove(name):
    p = paths(name)
    git("worktree", "remove", "--force", p["code"], check=False)
    shutil.rmtree(p["dir"], ignore_errors=True)


if __name__ == "__main__":
    import sys
    name, ref = sys.argv[1], sys.argv[2]
    checkout(name, ref)
    ok, log = build(name)
    print(log[-2000:])
