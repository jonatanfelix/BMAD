
import pytest


pytest.skip("Legacy ad-hoc async script; skip in automated tests", allow_module_level=True)

import sys
import os
import time
import ast
import inspect
from unittest.mock import MagicMock, patch

# Setup paths
current_dir = os.path.dirname(os.path.abspath(__file__))
root_dir = os.path.dirname(current_dir)
sys.path.append(root_dir)

print(f"Testing in: {root_dir}")

# Define the source file path
service_file = os.path.join(root_dir, "modules", "telegram_service.py")

# Function to extract the source code of handle_query
def extract_handler_source(filepath):
    with open(filepath, 'r', encoding='utf-8') as f:
        source = f.read()
    
    tree = ast.parse(source)
    
    # Find main function
    main_func = None
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == 'main':
            main_func = node
            break
            
    if not main_func:
        raise ValueError("Could not find main() function")
        
    # Find handle_query inside main
    handler_node = None
    for node in main_func.body:
        if isinstance(node, ast.FunctionDef) and node.name == 'handle_query':
            handler_node = node
            break
    
    if not handler_node:
        raise ValueError("Could not find handle_query() inside main()")
        
    # Extract lines
    lines = source.splitlines()
    # ast line numbers are 1-based
    start_line = handler_node.lineno - 1
    end_line = handler_node.end_lineno
    
    # Get the block
    block = lines[start_line:end_line]
    
    # Remove the decorator if it exists (it relies on 'bot')
    # Actually, the AST node includes decorators. We should strip them from the text if we want to compilation to work without 'bot' defined yet.
    # But we will define 'bot' in the exec scope.
    
    # Dedent
    # The function is indented because it's in main(). We need to unindent it to run as a standalone function.
    from textwrap import dedent
    # Join first to handle common indentation
    full_text = "\n".join(block)
    dedented_text = dedent(full_text)
    
    return dedented_text

# Get the source
print("Extracting handle_query source...")
handler_source = extract_handler_source(service_file)
# Remove the decorator line (first line usually) because @bot might not work exactly as expected in exec
# Actually, we can just Mock 'bot' and its decorators.
# But let's remove the decorator manually to be safe, we just want to test the function logic.
handler_lines = handler_source.splitlines()
if handler_lines[0].strip().startswith('@'):
    handler_source = "\n".join(handler_lines[1:])

print("Source extracted. Preparing execution context...")

# Dependencies
mock_logger = MagicMock()
mock_bot = MagicMock()
mock_config = {
    'telegram': {'enabled': True, 'bot_token': 'TEST', 'chat_id': '123'},
    'youtube': {'active_profile': 'default', 'privacy_status': 'private', 'seo_generation': {'enabled': True}},
    'output': {'cleanup_enabled': False}
}

# Mock Modules
sys.modules['telebot'] = MagicMock()
sys.modules['modules.youtube_uploader'] = MagicMock()
sys.modules['modules.seo_generator'] = MagicMock()
sys.modules['modules.llm_provider'] = MagicMock()

# Setup Global Context for exec
exec_globals = {
    'logger': mock_logger,
    'bot': mock_bot,
    'config': mock_config,
    'ROOT_DIR': Path(root_dir) if 'Path' in locals() else MagicMock(), # We'll fix imports next
    'json': json if 'json' in locals() else __import__('json'),
    'time': time,
    'Path': Path if 'Path' in locals() else __import__('pathlib').Path,
    'threading': MagicMock(),
    'MagicMock': MagicMock
}

# Add necessary imports to exec_globals or prepend them to source
# The function uses 'json', 'time', 'Path', 'logger', 'bot', 'ROOT_DIR', 'config'
from pathlib import Path
exec_globals['Path'] = Path
exec_globals['ROOT_DIR'] = Path(root_dir)

# Create Dummy Job Files
job_id = "job_TEST_ASYNC"
job_dir = os.path.join(root_dir, "runtime", "jobs", job_id)
os.makedirs(job_dir, exist_ok=True)
with open(os.path.join(job_dir, "output_vertical_1.mp4"), 'w') as f: f.write("video")
with open(os.path.join(job_dir, "transcript_1.json"), 'w') as f: f.write('{"segments": []}')

# Execute the function definition
exec(handler_source, exec_globals)
handle_query = exec_globals['handle_query']

# Create Mock Call
mock_call = MagicMock()
mock_call.data = f"approve:{job_id}:1"
mock_call.message.caption = "Test Caption"
mock_call.message.chat.id = 12345
mock_call.message.message_id = 999
mock_call.id = "CALL_ID"
mock_call.from_user.username = "tester"

print("\n--- 🏁 STARTING SPEED TEST (Simulated) ---")
start_time = time.time()

# Run Handler
handle_query(mock_call)

end_time = time.time()
duration = end_time - start_time
print(f"⏱️ Handler Duration: {duration:.4f} seconds")

# Verification
if duration < 0.2:
    print("✅ PASS: Instant Return (< 0.2s)")
else:
    print(f"❌ FAIL: Too slow ({duration:.2f}s)")

# Check if spinner stopped
if mock_bot.answer_callback_query.called:
    print("✅ PASS: Spinner stopped")
else:
    print("❌ FAIL: Spinner NOT stopped")

# Check if thread started
# We can check if 'threading.Thread' was called
mock_thread = exec_globals['threading'].Thread
if mock_thread.called:
    print("✅ PASS: Background Thread Spawned")
    # Verify target is the worker
    args = mock_thread.call_args[1]
    if args.get('daemon') is True:
        print("✅ PASS: Thread is Daemon")
else:
    print("❌ FAIL: No Thread Spawned")

import shutil
try:
    shutil.rmtree(job_dir)
except:
    pass
