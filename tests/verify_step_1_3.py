import yaml
import sys
from pathlib import Path
sys.path.append(str(Path.cwd()))

def verify_config_and_runner():
    from dotenv import load_dotenv, find_dotenv
    load_dotenv(find_dotenv(usecwd=True))
    
    # 1. Test Config Loading
    print("Testing Config...")
    with open('config/app_config.yaml') as f:
        config = yaml.safe_load(f)
        try:
            moment_provider = config['settings']['moment_selection']['provider']
            assert moment_provider == 'groq'
            assert 'groq' in config['settings']['moment_selection']
            print(f"✓ Config valid: provider={moment_provider}")
        except KeyError as e:
            print(f"❌ Config missing key: {e}")
            sys.exit(1)

    # 2. Test Runner Factory
    print("\nTesting Runner Factory...")
    try:
        # Mock runner.config loading since we are importing specific function
        from runner import get_provider
        
        # Test Groq instantiation
        provider = get_provider(config['settings'])
        print(f"✓ Provider instantiated: {provider.__class__.__name__}")
        
        if provider.__class__.__name__ != 'GroqProvider':
             print(f"❌ Expected GroqProvider, got {provider.__class__.__name__}")
             sys.exit(1)
             
    except ImportError as e:
        print(f"❌ Import failed: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Factory failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    verify_config_and_runner()
