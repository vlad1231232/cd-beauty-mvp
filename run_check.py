"""Временный скрипт: записать вывод manage.py check в файл."""
import subprocess
import sys

result = subprocess.run(
    [sys.executable, "manage.py", "check"],
    cwd=".",
    capture_output=True,
    text=True,
)
with open("check_output.txt", "w", encoding="utf-8") as f:
    f.write("stdout:\n")
    f.write(result.stdout or "")
    f.write("\nstderr:\n")
    f.write(result.stderr or "")
    f.write(f"\nexitcode: {result.returncode}\n")
print("Done. See check_output.txt")
