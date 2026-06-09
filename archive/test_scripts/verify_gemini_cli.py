import subprocess
import sys
import time

def test_stdin():
    print("Testing stdin piping to gemini...")
    try:
        # Simulate: echo "Tell me a short joke" | gemini
        process = subprocess.Popen(
            ["gemini"], 
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, 
            stderr=subprocess.PIPE,
            text=True,
            shell=True # Shell=True might be needed for piping if using actual | operator, but here we use Popen
        )
        # Wait, if I use Popen with executable "gemini", shell=True is unpredictable on windows.
        # Let's use shell=False and passed executable.
        # But wait, gemini is likely a batch file or cmd on windows? 
        # On windows `npm install -g` creates `gemini.cmd` usually.
        # If I call "gemini", subprocess logic on windows might need shell=True or explicit ".cmd".
        
        process = subprocess.Popen(
            ["gemini"], 
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, 
            stderr=subprocess.PIPE,
            text=True,
            shell=True # Try with shell=True to find the command in path
        )
        
        stdout, stderr = process.communicate(input="Tell me a one line joke.")
        
        print(f"STDOUT: {stdout}")
        print(f"STDERR: {stderr}")
        print(f"Return Code: {process.returncode}")
        
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    test_stdin()
