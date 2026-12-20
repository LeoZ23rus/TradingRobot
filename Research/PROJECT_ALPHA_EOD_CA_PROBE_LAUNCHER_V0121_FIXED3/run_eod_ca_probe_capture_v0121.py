#!/usr/bin/env python3
"""FIXED3: Reliable PROJECT ALPHA EOD CA probe runner; captures child stdout/stderr safely and validates the exact synthetic-test line."""
from __future__ import annotations
import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path


def ascii_line(value: str) -> str:
    return value.encode("ascii", "replace").decode("ascii")


def run_child(label: str, argv: list[str], out_dir: Path, log_path: Path, timeout: int = 240) -> tuple[int, str, str]:
    print(f"[{label}] START", flush=True)
    try:
        proc = subprocess.run(
            argv,
            cwd=str(Path(r"C:\New\TradingRobot")),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        stdout, stderr, rc = proc.stdout or "", proc.stderr or "", proc.returncode
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        stderr += f"\nWRAPPER_TIMEOUT after {timeout} seconds"
        rc = 124
    (out_dir / f"{label.lower()}.stdout.txt").write_text(stdout, encoding="utf-8")
    (out_dir / f"{label.lower()}.stderr.txt").write_text(stderr, encoding="utf-8")
    with log_path.open("a", encoding="utf-8") as log:
        log.write(f"\n===== {label} EXIT={rc} =====\n[STDOUT]\n{stdout}\n[STDERR]\n{stderr}\n")
    # Print only key diagnostics. Everything is retained in the UTF-8 files above.
    combined = (stdout + "\n" + stderr).splitlines()
    keys = ("SYNTHETIC", "PROBE", "TLS=", "HTTP=", "HTTP ", "COMPLETE", "ERROR", "FAIL", "PASS", "status=", "rows=")
    shown = 0
    for line in combined:
        if any(k.lower() in line.lower() for k in keys):
            print(ascii_line(line[:500]), flush=True)
            shown += 1
            if shown >= 45:
                print("[more details are in the full log]", flush=True)
                break
    print(f"[{label}] EXIT={rc}", flush=True)
    return rc, stdout, stderr


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--timeout", type=int, default=12)
    args = ap.parse_args()
    package = Path(args.package)
    input_file = Path(args.input)
    out_dir = Path(args.output)
    test_script = package / "test_eod_corporate_actions_calendar_v0121.py"
    probe_script = package / "alpha_eod_corporate_actions_calendar_v0121.py"
    for f in (test_script, probe_script, input_file):
        if not f.is_file():
            print("ERROR: required file not found: " + ascii_line(str(f)), flush=True)
            return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "probe_run.log"
    log_path.write_text(
        "PROJECT ALPHA EOD CA probe v0.1.2.1 - captured runner\n"
        f"Generated local: {dt.datetime.now().astimezone().isoformat()}\n"
        "Child processes use subprocess argv arrays; no shell redirection is used.\n",
        encoding="utf-8",
    )
    print("PROJECT ALPHA - EOD CA probe v0.1.2.1 (captured runner)", flush=True)
    print("Full logs are saved to files; this window shows key lines only.", flush=True)

    rc, out, err = run_child("SYNTHETIC_TESTS", [sys.executable, str(test_script)], out_dir, log_path)
    test_text = out + "\n" + err
    if rc != 0 or not re.search(r"SYNTHETIC TESTS:\s*13/13 PASS", test_text):
        print("ERROR: synthetic tests did not confirm 13/13 PASS. See log.", flush=True)
        return package_and_exit(out_dir, log_path, rc or 3)

    argv = [
        sys.executable, str(probe_script),
        "--input", str(input_file),
        "--from-date", "2007-01-01",
        "--till-date", "2026-12-05",
        "--probe-only",
        "--timeout", str(args.timeout),
        "--output", str(out_dir),
    ]
    rc, out, err = run_child("MOEX_PROBE", argv, out_dir, log_path, timeout=240)

    diag = out_dir / "probe_endpoint_diagnostics_v0121.json"
    if diag.is_file():
        try:
            data = json.loads(diag.read_text(encoding="utf-8"))
            print(f"PROBE RESULT: {data.get('probe_checks_passed', 0)}/{data.get('probe_checks_total', 4)}", flush=True)
            for item in data.get("results", []):
                print(ascii_line(f"{item.get('endpoint')}: {item.get('status')}"), flush=True)
        except Exception as exc:
            print("WARN: could not summarize diagnostics JSON: " + ascii_line(str(exc)), flush=True)
    else:
        print("WARN: diagnostics JSON was not created; inspect probe stdout/stderr logs.", flush=True)
    return package_and_exit(out_dir, log_path, rc)


def package_and_exit(out_dir: Path, log_path: Path, exit_code: int) -> int:
    desktop = Path.home() / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    archive = desktop / "PROJECT_ALPHA_EOD_CA_PROBE_V0121.zip"
    if archive.exists():
        archive.unlink()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file in sorted(out_dir.rglob("*")):
            if file.is_file():
                zf.write(file, file.relative_to(out_dir))
    print("RESULT ZIP: " + ascii_line(str(archive)), flush=True)
    print("FULL LOG: " + ascii_line(str(log_path)), flush=True)
    print("RUNNER EXIT: " + str(exit_code), flush=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
