import logging
from pathlib import Path

# Config
OUTPUT_FILE = "debug_box_style.ass"

header = """[Script Info]
Title: Test Box Style
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,60,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,2,10,10,200,1
Style: BoxHighlight,Arial,60,&H00FFFFFF,&H000000FF,&H00000000,&H00FF0000,-1,0,0,0,100,100,0,0,3,0,0,2,10,10,200,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

events = []

# Method 1: Karaoke Color Change (Image 2 style - Yellow Active)
# Inactive: White, Active: Yellow (&H00FFFF is Yellow in BGR)
# {\k20}{\c&H00FFFF}Halo{\c&HFFFFFF} {\k20}dunia
events.append("Dialogue: 0,0:00:00.00,0:00:02.00,Default,,0,0,0,,{\\k50}{\\c&H00FFFF}ActiveWord{\\c&HFFFFFF} {\\k50}Inactive")

# Method 2: Style Override for Box (\rBoxHighlight)
# This usually resets positioning, might be buggy in single line.
events.append("Dialogue: 0,0:00:02.00,0:00:04.00,Default,,0,0,0,,Normal {\\rBoxHighlight}Boxed{\\rDefault} Normal")

# Method 3: Outline Thickness Trick (Simulate box)
# Active: Border 20 (Thick), Inactive: Border 3
events.append("Dialogue: 0,0:00:04.00,0:00:06.00,Default,,0,0,0,,Normal {\\bord20\\3c&HFF0000}ThickBorder{\\bord3\\3c&H000000} Normal")

# Write
Path(OUTPUT_FILE).write_text(header + "\n".join(events), encoding='utf-8')
print(f"Generated {OUTPUT_FILE}")
