lines = open('d:/BMAD/runner.py', encoding='utf-8').readlines()
# Fix lines 470-474 again just to be safe (25 spaces)
indent_470 = ' ' * 25
lines[470] = indent_470 + '# We use subprocess to isolate the faster-whisper 0xC0000409 crash on exit.\n'
lines[471] = indent_470 + '# Even if it crashes at the end, as long as the JSON is written, we are good.\n'
lines[472] = indent_470 + 'import subprocess\n'
lines[473] = '\n'
lines[474] = indent_470 + 'logger.info(f"🎙️ Starting transcription (subprocess isolation)...")\n'

# Fix line 901 (index 900) to 28 spaces
indent_900 = ' ' * 28
lines[900] = indent_900 + 'import subprocess\n'

with open('d:/BMAD/runner.py', 'w', encoding='utf-8') as f:
    f.writelines(lines)
