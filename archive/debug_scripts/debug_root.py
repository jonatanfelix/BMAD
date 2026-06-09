
import sys
import os
from pathlib import Path

# Mock setup to allow import
sys.path.append(os.getcwd())

try:
    from modules import telegram_service
    print(f"File: {telegram_service.__file__}")
    print(f"Calculated ROOT_DIR: {telegram_service.ROOT_DIR}")
    print(f"Absolute ROOT_DIR: {telegram_service.ROOT_DIR.resolve()}")
except Exception as e:
    print(f"Import Error: {e}")
