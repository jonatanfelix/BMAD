import sys, yaml, time
from pathlib import Path

# Add ui/backend to sys.path so we mirror the environment of app.py
from runner import run_job

def expand_env_vars(config):
    import os
    if isinstance(config, dict):
        return {k: expand_env_vars(v) for k, v in config.items()}
    elif isinstance(config, list):
        return [expand_env_vars(v) for v in config]
    elif isinstance(config, str):
        return os.path.expandvars(config)
    return config

def load_config():
    config_path = Path("config/app_config.yaml")
    raw = yaml.safe_load(config_path.read_text(encoding='utf-8'))
    return expand_env_vars(raw)

if __name__ == "__main__":
    job_id = "job_1771596123"
    job_dir = Path(f"ui/runtime/jobs/{job_id}")
    print(f"Testing crash at {job_dir}")
    config = load_config()
    
    # Enable V2 explicitly
    if 'settings' not in config: config['settings'] = {}
    if 'smart_v2' not in config['settings']:
        config['settings']['smart_v2'] = {}
    config['settings']['smart_v2']['enabled'] = True
    if 'paths' not in config: config['paths'] = {}
    config['paths']['output_dir'] = str(job_dir.parent)
    
    try:
        run_job("https://www.youtube.com/watch?v=WQEdmaIkjFY", job_id, config)
    except Exception as e:
        print(f"CRASH CAUGHT: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
