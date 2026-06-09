
from pathlib import Path

runner_path = Path(r"d:\BMAD\runner.py")
lines = runner_path.read_text(encoding="utf-8").splitlines()

start = 455
end = 470

for i, line in enumerate(lines[start:end], start=start):
    print(f"{i+1}: {repr(line)}")
