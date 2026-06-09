import os
import sys
import site
import glob
from pathlib import Path

print(f"CWD: {os.getcwd()}")
print(f"Sys Prefix: {sys.prefix}")
print("Site Packages:")
for p in site.getsitepackages():
    print(f"  - {p}")

print("\nSearching for nvidia/cublas...")
found_dlls = []
for p in site.getsitepackages():
    # Recursive search for dll
    for f in Path(p).rglob("cublas64_12.dll"):
        print(f"FOUND: {f}")
        found_dlls.append(str(f))

if not found_dlls:
    print("WARNING: cublas64_12.dll NOT FOUND in site-packages!")
    # Search venv root
    print("Searching venv root...")
    for f in Path(sys.prefix).rglob("cublas64_12.dll"):
        print(f"FOUND in venv: {f}")
