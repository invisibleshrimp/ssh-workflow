"""Run every test file, each in its own process (each starts its own Tk app), and summarise.

    python tests\\run_all.py

Needs the same Python packages as the app (paramiko, pyte). Windows appear briefly for the tests
that use real mouse events. Nothing connects to a server: SSH logins are replaced by fakes.
"""
import subprocess
import sys
import time
from pathlib import Path

here = Path(__file__).resolve().parent
failed = []
started = time.time()
for test in sorted(here.glob("test_*.py")):
    result = subprocess.run([sys.executable, str(test)], cwd=here, capture_output=True, text=True, encoding="utf-8",
                            errors="replace")
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    print("\n".join(line for line in lines if "FAIL" in line or line.endswith("passed")))
    if result.returncode:
        failed.append(test.name)
        tail = [line for line in result.stderr.splitlines()
                if line.strip() and "invalid command name" not in line and "after\" script" not in line
                and "while executing" not in line and not line.strip().startswith('"')]
        if tail:
            print("\n".join("    " + line for line in tail[-12:]))
print(f"\n{'Alla tester gick igenom' if not failed else 'Misslyckades: ' + ', '.join(failed)} "
      f"({time.time() - started:.0f} s)")
sys.exit(1 if failed else 0)
