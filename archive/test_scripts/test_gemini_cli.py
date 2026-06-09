import logging
import sys
import os
import yaml
from pathlib import Path

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("TestGemini")

# Add project root to path
sys.path.append(os.getcwd())

from modules.gemini_cli_provider import GeminiCliProvider

def substitute_env_vars(config):
    """Recursively replace ${VAR} with environment variables."""
    if isinstance(config, dict):
        return {k: substitute_env_vars(v) for k, v in config.items()}
    elif isinstance(config, list):
        return [substitute_env_vars(v) for v in config]
    elif isinstance(config, str):
        if config.startswith("${") and config.endswith("}"):
            env_var = config[2:-1]
            return os.environ.get(env_var, config)
        return config
    else:
        return config

def load_config():
    config_path = Path("config/app_config.yaml")
    if not config_path.exists():
        raise FileNotFoundError("Config file missing: config/app_config.yaml")
    
    raw_config = yaml.safe_load(config_path.read_text(encoding='utf-8'))
    config = substitute_env_vars(raw_config)
    return config

def test_gemini():
    print("--- Testing Gemini CLI Provider ---")
    
    # 1. Load Real Config
    try:
        cfg = load_config()
    except Exception as e:
        print(f"❌ Config Load Failed: {e}")
        return

    print(f"Config Keys: {list(cfg.keys())}")
    if "settings" in cfg:
        print(f"Settings Keys: {list(cfg['settings'].keys())}")
    
    # Check Model in various places
    target_model = "UNKNOWN"
    if "moment_selection" in cfg and "gemini_cli" in cfg["moment_selection"]:
        target_model = cfg["moment_selection"]["gemini_cli"].get("model", "UNKNOWN")
    elif "settings" in cfg and "moment_selection" in cfg["settings"]:
        target_model = cfg["settings"]["moment_selection"].get("gemini_cli", {}).get("model", "UNKNOWN")
    
    print(f"Configured Model: {target_model}")
    
    if target_model != "gemini-3-flash-preview":
        print(f"⚠️ WARNING: Expected 'gemini-3-flash-preview', got '{target_model}'")
    
    # 2. Init Provider
    # GeminiCliProvider expects `config` dict, looks at config['gemini_cli'] OR config['moment_selection']['gemini_cli']
    # But wait, looking at gemini_cli_provider.py:
    # if config and "gemini_cli" in config: ...
    # elif config and "moment_selection" in config: ...
    # So we can pass the whole cfg.
    
    provider = GeminiCliProvider(cfg)
    
    print(f"Provider initialized with model: {provider.model_name}")
    
    # 3. Test Connection
    print("\n--- Sending Prompt: 'Hello, are you Gemini 3?' ---")
    try:
        response = provider.generate_content("Hello. Are you Gemini 3? Please reply with 'Yes I am' if you are.")
        print(f"\n✅ RESPONSE:\n{response}")
    except Exception as e:
        print(f"\n❌ ERROR:\n{e}")

if __name__ == "__main__":
    test_gemini()
