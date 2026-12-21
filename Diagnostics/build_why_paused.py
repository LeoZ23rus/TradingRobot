"""Package the standard-library reader as one Windows command file."""

from pathlib import Path

SOURCE = (
    Path(__file__).resolve().parents[1] / "Python" / "alpha_paper" / "market_reason.py"
)

# Python -x skips @echo off. The batch commands are then a multiline string
# in Python. CMD exits before reaching the Python source.
HEADER = '''@echo off
rem = """
setlocal DisableDelayedExpansion
python -I -S -B -X utf8 -x "%~f0" "%~1"
set "result=%errorlevel%"
pause
exit /b %result%
"""
'''


def build(dest):
    source = SOURCE.read_text(encoding="utf-8")
    dest.write_bytes((HEADER + source).replace("\n", "\r\n").encode("utf-8"))


if __name__ == "__main__":
    build(Path("WHY_PAUSED_FIX.cmd"))
