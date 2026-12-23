"""Command line."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def serve(a: argparse.Namespace) -> int:
    import uvicorn

    from .api import create_app
    from .commands import Role
    from .live import LiveSession
    from .modbus import check_host

    # In a container the port has to listen on all addresses; compose.yaml publishes it on 127.0.0.1 only.
    in_container = os.environ.get("PROCVAL_CONTAINER") == "1"
    host = "0.0.0.0" if in_container else check_host(a.host)  # noqa: S104
    app = create_app(LiveSession(a.modbus_port))
    tokens = app.state.tokens
    base = f"http://127.0.0.1:{a.port}/"
    print(f"View only:  {base}")
    print(
        f"Operate:    {base}#operator={tokens[Role.OPERATOR]}&simulation={tokens[Role.SIMULATION]}",
        flush=True,
    )
    uvicorn.run(app, host=host, port=a.port, log_level="warning", server_header=False)
    return 0


def scenarios(a: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    from .scenarios import load, run_scenario

    chosen = [s for s in load() if (not a.ids and s.group != "held_out") or s.id in a.ids]
    if not chosen:
        print("no such scenario")
        return 2
    with ProcessPoolExecutor(min(a.workers, len(chosen))) as pool:
        results = list(pool.map(run_scenario, chosen))
    for r in results:
        print(f"{'PASS' if r['passed'] else 'FAIL'}  {r['id']}  {r['title']}")
        for c in r["checks"]:
            if a.verbose or not c["passed"]:
                print(f"      {'ok  ' if c['passed'] else 'FAIL'} {c['name']}: {c['detail']}")
    failed = sum(not r["passed"] for r in results)
    print(f"{len(results) - failed} of {len(results)} passed")
    return int(failed > 0)


def evaluate(a: argparse.Namespace) -> int:
    from . import evaluation, evaluation2, evaluation3

    study = evaluation2.SECOND if a.protocol == 2 else evaluation3.THIRD
    if a.action == "freeze":
        if a.protocol == 1:
            evaluation.freeze()
        else:
            evaluation2.freeze(study.protocol, study.lock)
        return 0
    if a.action == "run":
        result = evaluation.run(a.workers) if a.protocol == 1 else evaluation2.run(a.workers, study)
        for g in result["gates"]:
            print(
                f"{'met   ' if g['met'] else 'MISSED'} {g['gate']}: {g['value']} ({g['relation']} {g['limit']})"
            )
        return 0
    if a.protocol == 1:
        problems = evaluation.reproduce(a.workers, a.part, a.parts)
    else:
        problems = evaluation2.reproduce(a.workers, a.part, a.parts, study=study)
    print(f"{len(problems)} differences from the stored result")
    for p in problems[:40]:
        print(" ", p)
    return int(len(problems) > 0)


def performance(a: argparse.Namespace) -> int:
    from .performance import measure

    text = json.dumps(measure(), indent=1)
    print(text)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    return 0


def replay(a: argparse.Namespace) -> int:
    from .replay import export

    export(a.folder)
    return 0


def report(a: argparse.Namespace) -> int:
    from .report import write

    old = write(check=a.check)
    print("\n".join(old) if old else "all generated files are up to date")
    return int(a.check and bool(old))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="procval", description="Simulated two-tank process with PLC-style control"
    )
    sub = p.add_subparsers(dest="command", required=True)
    workers = max(1, min(8, (os.cpu_count() or 2) - 2))

    s = sub.add_parser(
        "serve", help="start the simulator, the Modbus server and the operator screen on localhost"
    )
    s.add_argument("--host", default="127.0.0.1", help="loopback address")
    s.add_argument("--port", type=int, default=8080)
    s.add_argument("--modbus-port", type=int, default=15020)
    s.set_defaults(run=serve)

    s = sub.add_parser("scenarios", help="run scenarios, without ids all development and tuning scenarios")
    s.add_argument("ids", nargs="*")
    s.add_argument("--workers", type=int, default=workers)
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(run=scenarios)

    s = sub.add_parser("evaluate", help="frozen evaluation: freeze, run once, reproduce")
    s.add_argument("action", choices=["freeze", "run", "reproduce"])
    s.add_argument("--workers", type=int, default=workers)
    s.add_argument(
        "--protocol", type=int, choices=[1, 2, 3], default=3, help="1: first evaluation, 14 of 15 met"
    )
    s.add_argument("--part", type=int, default=0)
    s.add_argument("--parts", type=int, default=1)
    s.set_defaults(run=evaluate)

    s = sub.add_parser("performance", help="measure timing and memory on this computer")
    s.add_argument("--out", type=Path)
    s.set_defaults(run=performance)

    s = sub.add_parser("export-replay", help="write the recorded runs of the replay")
    s.add_argument("folder", type=Path)
    s.set_defaults(run=replay)

    s = sub.add_parser("report", help="write the tables of the documentation and of the operator screen")
    s.add_argument("--check", action="store_true", help="only check that they are up to date")
    s.set_defaults(run=report)

    a = p.parse_args(argv)
    return int(a.run(a))


if __name__ == "__main__":
    raise SystemExit(main())
