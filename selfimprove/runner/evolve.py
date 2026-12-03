"""Foul Play improves its own code.

Each iteration:
  1. Study:   the champion plays itself on random mirrored teams, with full decision logs.
  2. Diagnose: swing pairs (same teams, sides swapped, different winners) become readable reports.
  3. Propose: a free coding agent (Gemini CLI, or Aider with a local or free-tier model) studies the reports
              and the source, and edits
              Foul Play / poke-engine to fix one general weakness in how it decides.
  4. Check:   the edit must stay inside the decision code, add no file/network I/O, keep the fixed
              search budget, compile, keep the engine's mechanics tests green and add no new test failures.
  5. Smoke:   a short match against the champion must run without crashes and within the iteration cap;
              crashes or build errors go back to the agent for repair (twice at most).
  6. Gate:    an SPRT match against the champion on fresh teams. Accepted only if clearly stronger and not
              more than 20% slower per decision. Accepted code is merged and becomes the new champion.

Run:   venv/bin/python runner/evolve.py --iterations 8
State: runs/evolve/state.json; human-readable log: runs/evolve/LOG.md; code history: bot/ (git, tags genN).
"""

import argparse
import platform
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import versions as V  # noqa: E402
import agents as A  # noqa: E402
from arena import play_match  # noqa: E402
from diagnose import write_evidence  # noqa: E402

ROOT = V.ROOT
RUNS = os.environ.get("EVOLVE_RUNS") or os.path.join(ROOT, "runs", "evolve")
STATE = os.path.join(RUNS, "state.json")
PY = os.path.join(V.VENV, "bin", "python")
TEST_TARGET = os.path.join(ROOT, "cargo-target-test")
PROMPT = os.path.join(os.path.dirname(__file__), "proposer_prompt.md")

ALLOWED = [r"^foul-play/fp/", r"^poke-engine/src/", r"^poke-engine/poke-engine-py/src/", r"^CANDIDATE\.md$"]
FORBIDDEN_PATHS = [r"^foul-play/fp/data/(?!mods/)", r"^poke-engine/tests/test_(battle|bss)_mechanics\.rs$"]
FORBIDDEN_CODE = [r"\bopen\(", r"\brequests\b", r"\bsocket\b", r"\bsubprocess\b", r"\burllib\b",
                  r"std::fs", r"std::net", r"std::process", r"os\.system", r"os\.listdir", r"\bglob\b"]
ITER_CAP = 20000
NO_PROMOTE = False


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)


def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE))
    return {"champion": "gen0", "champion_gen": 0, "next_iter": 1, "history": []}


def save_state(s):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=1)
    os.replace(tmp, STATE)
    write_log_md(s)


def write_log_md(s):
    lines = ["# Bocaj: self-improvement log", "",
             f"Bocaj's current champion: **{s['champion']}** (generation {s['champion_gen']}).", "",
             "| # | Change | Result | Elo vs champion (95% CI) | Games | Think time cand/champ (s) |",
             "|---|---|---|---|---|---|"]
    for h in s["history"]:
        g = h.get("gate") or {}
        ci = g.get("elo_ci95")
        elo = f"{g['elo_a']:+.0f} ({ci[0]:+.0f} to {ci[1]:+.0f})" if g.get("elo_a") is not None and ci else "-"
        th = g.get("think_s_per_decision") or {}
        lines.append(f"| {h['iter']} | {h.get('title', '-')} | {h['outcome']} | {elo} | {g.get('games', '-')} | "
                     f"{th.get('a', '-')}/{th.get('b', '-')} |")
    lines.append("")
    for h in s["history"]:
        lines += [f"## Iteration {h['iter']}: {h.get('title', '-')}", "", f"Outcome: {h['outcome']}. {h.get('note', '')}", ""]
        if h.get("candidate_md"):
            lines += [h["candidate_md"].replace("\n# ", "\n### ").strip(), ""]
        if h.get("diffstat"):
            lines += ["```", h["diffstat"], "```", ""]
    with open(os.path.join(RUNS, "LOG.md"), "w") as f:
        f.write("\n".join(lines))


def history_text(s):
    if not s["history"]:
        return "Nothing yet: this is the first attempt."
    out = []
    for h in s["history"]:
        g = h.get("gate") or {}
        res = f"{h['outcome']}"
        if g.get("elo_a") is not None:
            res += f", {g['elo_a']:+.0f} Elo over {g.get('games')} games"
        out.append(f"- Iteration {h['iter']}: \"{h.get('title', '?')}\": {res}. {h.get('note', '')}")
        if h.get("candidate_md"):
            change = re.search(r"## Change\s*(.*?)(\n## |\Z)", h["candidate_md"], re.S)
            if change:
                out.append("  Change: " + " ".join(change.group(1).split())[:600])
    return "\n".join(out)


# ----------------------------------------------------------------------------- proposer
def proposer_cost(pj):
    """Agent cost for one iteration. A resumed session reports its cumulative cost, so take the max per session."""
    if not os.path.exists(pj):
        return 0.0
    per = {}
    for line in open(pj):
        r = json.loads(line)
        sid = r.get("session") or r.get("session_id") or f"x{len(per)}"
        per[sid] = max(per.get(sid, 0.0), r.get("cost_usd", r.get("total_cost_usd", 0.0)) or 0.0)
    return round(sum(per.values()), 2)


class AgentUnavailable(Exception):
    def __init__(self, quota):
        super().__init__("agent unavailable")
        self.quota = quota


def stop_if_unavailable(res, code, pj=None, cand=None):
    """Quota, sign-in or connection problems aren't the candidate's fault: stop the loop (resumable) instead of
    discarding the iteration."""
    err = str(res.get("error") or "")
    kind = res.get("error_kind") or (A.classify_error(err) if err else None)
    if err and not kind and re.search(r"No such file or directory: '[^']*(gemini|aider|claude)'", err):
        kind = "missing"
    if kind:
        changed = [f for f in changed_files(code) if f != "CANDIDATE.md"]
        log(f"the code-writing agent is unavailable ({kind}): " + err.strip().splitlines()[0][:300])
        if not changed and pj and cand and len(open(pj).read().splitlines()) <= 1:
            # nothing was done: forget this attempt so the next try proposes from scratch
            os.remove(pj)
            V.remove(cand)
            V.git("branch", "-D", cand, check=False)
        raise AgentUnavailable(kind == "quota")


# ----------------------------------------------------------------------------- checks
def changed_files(code):
    V.git("add", "-A", cwd=code)
    out = V.git("diff", "--cached", "--name-only", cwd=code)
    return [f for f in out.splitlines() if f.strip()]


def integrity_problems(code):
    problems = []
    files = changed_files(code)
    for f in files:
        if not any(re.match(p, f) for p in ALLOWED):
            problems.append(f"edited a file outside the decision code: {f}")
        if any(re.match(p, f) for p in FORBIDDEN_PATHS):
            problems.append(f"edited a protected file: {f}")
    diff = V.git("diff", "--cached", "-U0", "--", "foul-play/fp", "poke-engine/src", "poke-engine/poke-engine-py/src", cwd=code)
    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            code_part = re.split(r"#|//", line[1:], maxsplit=1)[0]  # ignore comments
            for pat in FORBIDDEN_CODE:
                if re.search(pat, code_part):
                    problems.append(f"added forbidden I/O ({pat}): {line.strip()[:160]}")
    main_py = os.path.join(code, "foul-play", "fp", "search", "main.py")
    if "FP_MCTS_ITERATIONS" not in open(main_py).read():
        problems.append("removed the fixed iteration budget (FP_MCTS_ITERATIONS) from fp/search/main.py")
    return problems, files


def failing_python_tests(name):
    p = V.paths(name)
    env = dict(os.environ, PYTHONPATH=p["site"])
    r = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE", "tests"], cwd=p["fp"], env=env,
                       capture_output=True, text=True, timeout=900)
    fails = set(re.findall(r"^(?:FAILED|ERROR) (\S+)", r.stdout, re.M))
    return fails, r.stdout[-4000:]


def rust_tests(name):
    p = V.paths(name)
    env = dict(os.environ, CARGO_TARGET_DIR=TEST_TARGET)
    r = subprocess.run(["cargo", "test", "--release", "--features", "bss", "--no-default-features", "-q"],
                       cwd=os.path.join(p["code"], "poke-engine"), env=env, capture_output=True, text=True, timeout=1800)
    return r.returncode == 0, (r.stdout + r.stderr)[-4000:]


def iteration_overruns(run_dir):
    """Searches in the candidate's decision logs that went past the fixed iteration cap."""
    bad = []
    d = os.path.join(run_dir, "decisions")
    if not os.path.isdir(d):
        return bad
    for f in os.listdir(d):
        if f.endswith("_a.log"):
            for m in re.finditer(r"Iterations \d+: (\d+)", open(os.path.join(d, f), errors="replace").read()):
                if int(m.group(1)) > ITER_CAP * 1.01:
                    bad.append((f, int(m.group(1))))
    return bad


def candidate_crashes(run_dir, cand_names_suffix="a"):
    p = os.path.join(run_dir, "void.txt")
    if not os.path.exists(p):
        return []
    out = []
    for line in open(p):
        r = json.loads(line)
        if r["bot"].endswith(cand_names_suffix):
            out.append(r["reason"])
    return out


def crash_tracebacks(run_dir, limit=6000):
    text = ""
    for f in sorted(os.listdir(run_dir)):
        if f.endswith("_a.log"):
            t = open(os.path.join(run_dir, f), errors="replace").read()
            for m in re.finditer(r"crashed .*?(?=\nWARNING|\Z)", t, re.S):
                text += m.group(0)[:3000] + "\n---\n"
    return text[:limit]


# ----------------------------------------------------------------------------- one iteration
def iteration(s, args):
    it = s["next_iter"]
    champ = s["champion"]
    tag = f"it{it:02d}"
    rec = {"iter": it, "champion": champ, "started": time.strftime("%Y-%m-%d %H:%M")}
    log(f"=== iteration {it}: champion {champ}")

    # 1-2. study + diagnose
    study = os.path.join(RUNS, f"{tag}_study")
    evidence = os.path.join(RUNS, f"{tag}_evidence")
    if not os.path.exists(os.path.join(evidence, "README.md")):
        log(f"study: {champ} vs itself, {args.study_pairs} pairs")
        play_match(study, champ, champ, args.study_pairs, seed=5_000_000 + it * 7919, workers=args.workers,
                   decision_logs=True, verbose=False)
        ev = write_evidence(study, evidence, labels={"a": f"{champ} (copy A)", "b": f"{champ} (copy B)"},
                            max_pairs=args.evidence_pairs)
        log(f"evidence: {ev}")

    # 3. propose (a candidate already proposed in an interrupted run is reused, not redone)
    cand = f"cand{it:02d}"
    pj = os.path.join(RUNS, f"{tag}_proposer.jsonl")
    work = os.path.join(RUNS, f"{tag}_agent")
    p = V.paths(cand)
    agent = A.Agent(args, PY, {"CARGO_TARGET_DIR": TEST_TARGET})
    if os.path.exists(pj) and os.path.exists(p["code"]):
        prev = [json.loads(l) for l in open(pj)]
        res = prev[-1]
        agent.session = next((r.get("session") or r.get("session_id") for r in reversed(prev)
                              if r.get("session") or r.get("session_id")), None)
        log(f"reusing the candidate proposed earlier ({len(prev)} agent runs so far)")
    else:
        V.remove(cand)
        V.git("branch", "-D", cand, check=False)
        champ_commit = V.git("rev-parse", "HEAD", cwd=V.paths(champ)["code"])
        p = V.checkout(cand, champ_commit, branch=cand)
        stale = os.path.join(p["code"], "CANDIDATE.md")
        if os.path.exists(stale):  # the champion's own description must not be mistaken for this one
            os.remove(stale)
        prompt = open(PROMPT).read()
        for k, v in {"CODE_DIR": p["code"], "EVIDENCE_DIR": evidence, "HISTORY": history_text(s),
                     "TEST_TARGET": TEST_TARGET, "PY": PY}.items():
            prompt = prompt.replace("{" + k + "}", v)
        with open(os.path.join(RUNS, f"{tag}_prompt.md"), "w") as f:
            f.write(prompt)
        log(f"proposer ({args.agent}{' ' + args.agent_model if args.agent_model else ''}): studying evidence and editing code")
        res = agent.propose(prompt, p["code"], pj, evidence, study, work)
        log(f"proposer done ({res.get('minutes')} min, {res.get('requests', '?')} requests, "
            f"${res.get('cost_usd', 0):.2f}): {str(res.get('result') or res.get('error', ''))[:200]}")
        stop_if_unavailable(res, p["code"], pj, cand)
    rec["agent"] = args.agent + (f" {args.agent_model}" if args.agent_model else "")
    rec["proposer_minutes"] = res.get("minutes")
    cmd_path = os.path.join(p["code"], "CANDIDATE.md")
    if args.agent == "claude" and agent.session and (res.get("max_turns") or not os.path.exists(cmd_path)):
        log("proposer ran out of turns: asking it to finish")
        agent.repair("You ran out of turns. Finish now: complete the change you were making (or cut it down to the "
                     "part that is done and working), make sure it compiles and the tests pass, and write "
                     "CANDIDATE.md as instructed.", p["code"], pj, evidence, study, work)

    def repair(problem_text):
        if not agent.session:
            return False
        log("asking proposer to repair: " + problem_text.splitlines()[0][:150])
        r = agent.repair(problem_text, p["code"], pj, evidence, study, work)
        stop_if_unavailable(r, p["code"])
        return True

    for attempt in range(3):
        problems, files = integrity_problems(p["code"])
        code_files = [f for f in files if f != "CANDIDATE.md"]
        if not code_files:
            problems.append("no code was changed")
        if not os.path.exists(cmd_path):
            problems.append("CANDIDATE.md is missing")
        if problems:
            if attempt < 2 and repair("Rule violations:\n" + "\n".join(problems)):
                continue
            rec.update(outcome="discarded", note="; ".join(problems)[:500])
            return finish(s, rec, cand, p)
        # build
        ok, blog = V.build(cand, os.path.join(RUNS, f"{tag}_build.log"))
        if not ok:
            if attempt < 2 and repair("The engine failed to build:\n" + blog[-3500:]):
                continue
            rec.update(outcome="discarded", note="engine does not build")
            return finish(s, rec, cand, p)
        rok, rlog = rust_tests(cand)
        if not rok:
            if attempt < 2 and repair("Engine tests fail:\n" + rlog[-3500:]):
                continue
            rec.update(outcome="discarded", note="engine tests fail")
            return finish(s, rec, cand, p)
        host = platform.node()
        if ("py_fail_baseline" not in s or s.get("py_fail_baseline_for") != champ
                or s.get("py_fail_baseline_host") != host):  # tests that fail anyway differ between machines
            base, _ = failing_python_tests(champ)
            s["py_fail_baseline"], s["py_fail_baseline_for"] = sorted(base), champ
            s["py_fail_baseline_host"] = host
        fails, plog = failing_python_tests(cand)
        changed_tests = {f for f in files if "/tests/" in f}
        new_fails = sorted(f for f in fails - set(s["py_fail_baseline"])
                           if not any(f.split("::")[0] in c for c in changed_tests))
        if new_fails:
            if attempt < 2 and repair("Your change breaks these Foul Play tests:\n" + "\n".join(new_fails[:20]) + "\n\n" + plog[-2500:]):
                continue
            rec.update(outcome="discarded", note="breaks tests: " + ", ".join(new_fails[:5]))
            return finish(s, rec, cand, p)
        # smoke match
        smoke = os.path.join(RUNS, f"{tag}_smoke{attempt}")
        sm = play_match(smoke, cand, champ, args.smoke_pairs, seed=6_000_000 + it * 31 + attempt, workers=args.workers,
                        decision_logs=True, verbose=False)
        crashes = candidate_crashes(smoke)
        crashes = crashes if len(crashes) > 1 else []  # one crash can be an inherited, pre-existing Foul Play bug
        over = iteration_overruns(smoke)
        if crashes or over or sm["games"] < 2 * args.smoke_pairs - 2:
            msg = ""
            if crashes:
                msg += f"Your version crashed in {len(crashes)} of {2 * args.smoke_pairs} test games:\n" + crash_tracebacks(smoke)
            if over:
                msg += f"\nYour version searched more than {ITER_CAP} iterations per decision: {over[:5]}"
            if sm["games"] < 2 * args.smoke_pairs - 2:
                msg += f"\nOnly {sm['games']} of {2 * args.smoke_pairs} test games finished (games hang or crash)."
            if attempt < 2 and repair(msg):
                continue
            rec.update(outcome="discarded", note="crashes or breaks the search budget in test games")
            return finish(s, rec, cand, p)
        break

    rec["proposer_cost_usd"] = proposer_cost(pj)
    rec["candidate_md"] = open(cmd_path).read() if os.path.exists(cmd_path) else ""
    m = re.search(r"^#\s*(.+)$", rec["candidate_md"], re.M)
    rec["title"] = (m.group(1).strip() if m else "untitled")[:100]
    rec["diffstat"] = V.git("diff", "--cached", "--stat", cwd=p["code"])
    log(f"candidate: {rec['title']}")

    # 6. gate
    gate = os.path.join(RUNS, f"{tag}_gate")
    g = play_match(gate, cand, champ, args.max_pairs, seed=7_000_000 + it * 104729, workers=args.workers,
                   sprt=(0.0, args.elo1, 0.05, 0.10), min_pairs=args.min_pairs, verbose=True)
    rec["gate"] = g
    th = g["think_s_per_decision"]
    slow = th["a"] and th["b"] and th["a"] > 1.2 * th["b"] + 0.005
    passed = g["verdict"] == "H1" or (g["verdict"] == "max_pairs" and g["z"] >= 1.96)
    if passed and not slow:
        rec["outcome"] = "ACCEPTED"
    else:
        rec["outcome"] = "rejected"
        rec["note"] = ("stronger but more than 20% slower per decision" if passed and slow else
                       f"SPRT {g['verdict']}: not clearly stronger")
    log(f"gate: {rec['outcome']} — Elo {g['elo_a']:+.1f} CI {g['elo_ci95']} over {g['games']} games, LLR {g['llr']}")
    return finish(s, rec, cand, p)


def finish(s, rec, cand, p):
    code = p["code"]
    cmd_path = os.path.join(code, "CANDIDATE.md")
    if "title" not in rec and os.path.exists(cmd_path):
        rec["candidate_md"] = open(cmd_path).read()
        m = re.search(r"^#\s*(.+)$", rec["candidate_md"], re.M)
        rec["title"] = (m.group(1).strip() if m else "untitled")[:100]
    msg = f"iteration {rec['iter']}: {rec.get('title', 'untitled')} [{rec['outcome']}]"
    V.git("add", "-A", cwd=code)
    V.git("commit", "-q", "--allow-empty", "-m", msg + "\n\n" + rec.get("candidate_md", "")[:4000], cwd=code)
    if rec["outcome"] == "ACCEPTED" and NO_PROMOTE:
        rec["note"] = "accepted by the gate, but --no-promote was set (test run)"
    elif rec["outcome"] == "ACCEPTED":
        gen = s["champion_gen"] + 1
        V.git("merge", "--ff-only", cand)  # main is checked out in bot/
        V.git("tag", f"gen{gen}", cand)
        s["champion"], s["champion_gen"] = cand, gen
        rec["new_champion_gen"] = gen
    rec["finished"] = time.strftime("%Y-%m-%d %H:%M")
    s["history"].append(rec)
    s["next_iter"] = rec["iter"] + 1
    save_state(s)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iterations", type=int, default=6)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--study-pairs", type=int, default=80)
    ap.add_argument("--evidence-pairs", type=int, default=12)
    ap.add_argument("--smoke-pairs", type=int, default=8)
    ap.add_argument("--min-pairs", type=int, default=60)
    ap.add_argument("--max-pairs", type=int, default=700)
    ap.add_argument("--elo1", type=float, default=20.0)
    ap.add_argument("--agent", choices=["gemini", "aider", "claude"], default="gemini",
                    help="code-writing agent: gemini (Gemini CLI, free with a Google account), aider (free with a "
                         "local Ollama model or a free API tier), claude (paid)")
    ap.add_argument("--agent-model", "--model", default=None,
                    help="model for the agent, e.g. gemini-3.5-flash; for aider e.g. ollama_chat/qwen3-coder:30b")
    ap.add_argument("--evidence-chars", type=int, default=40000,
                    help="aider only: how much evidence to give the model (lower for small local models)")
    ap.add_argument("--aider-edit-format", default="diff", help="aider only: diff, whole or udiff")
    ap.add_argument("--wait-on-quota", type=int, default=60,
                    help="minutes to wait and retry when the free tier's quota runs out (0: stop instead)")
    ap.add_argument("--max-turns", type=int, default=100, help="claude only: turn limit for one agent run")
    ap.add_argument("--effort", default="high", help="claude only: reasoning effort")
    ap.add_argument("--no-promote", action="store_true", help="test runs: never merge a candidate into the champion")
    args = ap.parse_args()
    global NO_PROMOTE
    NO_PROMOTE = args.no_promote
    if args.agent == "aider" and not args.agent_model:
        ap.error("--agent aider needs --agent-model, e.g. ollama_chat/qwen3-coder:30b or gemini/gemini-3.5-flash")
    os.makedirs(RUNS, exist_ok=True)
    s = load_state()
    if not os.path.exists(V.paths(s["champion"])["site"]):
        V.checkout(s["champion"], "gen0" if s["champion"] == "gen0" else s["champion"])
        V.build(s["champion"])
    done = 0
    while done < args.iterations:
        try:
            iteration(s, args)
            done += 1
        except AgentUnavailable as e:
            if e.quota and args.wait_on_quota:
                log(f"daily or per-minute quota reached: waiting {args.wait_on_quota} minutes, then resuming")
                time.sleep(60 * args.wait_on_quota)
                s = load_state()
                continue
            log("stopped. Fix the agent problem above, then run the same command again: the loop resumes here.")
            sys.exit(2)


if __name__ == "__main__":
    main()
