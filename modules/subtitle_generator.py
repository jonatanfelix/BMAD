import json
import logging
from pathlib import Path
import math

logger = logging.getLogger(__name__)

# BGR Palettes
PALETTES = {
    "rainbow": [
        "&H0000FF", # Red
        "&H0080FF", # Orange
        "&H00FFFF", # Yellow
        "&H00FF00", # Green
        "&HFFFF00", # Cyan
        "&HFF0000", # Blue
        "&HFF00FF"  # Magenta
    ],
    "pastel": [
        "&HC1B6FF", "&HE6E6B3", "&HD1FFC2", "&HD9FAFF"
    ],
    "neon": [
        "&H00FF33", "&HFF00FF", "&HFF3300"
    ]
}

class SubtitleGenerator:
    def __init__(self, config):
        """
        Initialize with full config object.
        Expects config['settings']['subtitle_generation'] or falls back to defaults.
        """
        # Handle both flat config or nested settings
        self.sub_config = config.get('settings', {}).get('subtitle_generation', {})
        if not self.sub_config:
             self.sub_config = config.get('subtitle_generation', {}) # Fallback
             
        self.enabled = self.sub_config.get('enabled', True)
        self.words_per_phrase = self.sub_config.get('words_per_phrase', 4)
        self.min_phrase_len = self.sub_config.get('min_phrase_duration', 0.3)
        self.max_phrase_len = self.sub_config.get('max_phrase_duration', 2.0)
        
        # Rendering settings
        self.render_opts = self.sub_config.get('rendering', {})
        self.style = self.render_opts.get('style', 'simple')
        
        # Colorful settings
        self.palette_name = self.render_opts.get('colorful', {}).get('palette', 'rainbow')
        self.palette = PALETTES.get(self.palette_name, PALETTES['rainbow'])
        
        # Karaoke settings
        self.highlight_color = self.render_opts.get('karaoke', {}).get('highlight_color', '&H00FFFF00')

    def generate(self, transcript_path, output_path):
        """Main generation entry point."""
        if not self.enabled:
            logger.info("🚫 Subtitle generation disabled.")
            return False

        path = Path(transcript_path)
        if not path.exists():
            logger.error(f"❌ Transcript missing: {path}")
            return False

        try:
            # 1. Load & Parse
            words = self._load_transcript(path)
            if not words:
                logger.warning("⚠️ No words found in transcript.")
                return False
                
            # 2. Group Words
            phrases = self._group_words_into_phrases(words)
            
            # 3. Generate ASS
            ass_content = self._generate_ass_content(phrases)
            
            # 4. Write File
            Path(output_path).write_text(ass_content, encoding='utf-8')
            logger.info(f"📝 Generated Subtitles ({self.style}): {output_path} ({len(phrases)} phrases)")
            return True
            
        except Exception as e:
            logger.error(f"❌ ASS Generation failed: {e}")
            # Fallback to SRT
            srt_path = str(output_path).replace('.ass', '.srt')
            self._generate_srt_fallback(phrases if 'phrases' in locals() else [], srt_path)
            return False

    def _load_transcript(self, path):
        """Flatten transcript into single list of words."""
        data = json.loads(path.read_text(encoding='utf-8'))
        all_words = []
        for segment in data.get('segments', []):
            for w in segment.get('words', []):
                all_words.append({
                    'word': w['word'].strip(),
                    'start': float(w['start']),
                    'end': float(w['end'])
                })
        return all_words

    def _group_words_into_phrases(self, words):
        """Group consecutive words into phrases based on length/duration."""
        phrases = []
        current_phrase = []
        
        for word in words:
            current_phrase.append(word)
            
            # Check conditions to break phrase
            
            # 1. Punctuation break
            if word['word'].endswith(('.', '?', '!', ',')):
                phrases.append(self._finalize_phrase(current_phrase))
                current_phrase = []
                continue
                
            # 2. Max words reached
            if len(current_phrase) >= self.words_per_phrase:
                phrases.append(self._finalize_phrase(current_phrase))
                current_phrase = []
                continue
               
        # Flush remainder
        if current_phrase:
            phrases.append(self._finalize_phrase(current_phrase))
            
        return phrases

    def _finalize_phrase(self, words):
        """Calculate start/end of phrase from component words."""
        if not words: return None
        return {
            'text': " ".join(w['word'] for w in words),
            'start': words[0]['start'],
            'end': words[-1]['end'],
            'words': words # Keep detailed words for karaoke
        }

    def _format_time(self, seconds):       
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        cs = int((seconds * 100) % 100)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    def _generate_ass_content(self, phrases):
        """Build ASS file string."""
        header = f"""[Script Info]
Title: BMAD Auto-Generated
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{self.render_opts.get('font', 'Arial')},{self.render_opts.get('font_size', 48)},{self.render_opts.get('primary_color', '&H00FFFFFF')},{self.render_opts.get('outline_color', '&H000000FF')},&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,{self.render_opts.get('outline_width', 3)},0,2,10,10,200,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
        events = []
        for i, p in enumerate(phrases):
            start_fmt = self._format_time(p['start'])
            end_fmt = self._format_time(p['end'])
            
            # Content Generation based on Style
            text_content = ""
            
            if self.style == "simple":
                text_content = p['text']
                
            elif self.style == "colorful":
                # Cycle colors per word
                parts = []
                for j, w in enumerate(p['words']):
                    color = self.palette[(i + j) % len(self.palette)]
                    parts.append(f"{{\\c{color}}}{w['word']}")
                text_content = " ".join(parts)
                
            elif self.style == "karaoke":
                # Karaoke Tags {\k20}
                parts = []
                last_end = p['start']
                for w in p['words']:
                    w_dur = int((w['end'] - w['start']) * 100)
                    gap_dur = int((w['start'] - last_end) * 100)
                    
            elif self.style == "highlight":
                # Pop Style / Box Style:
                # We want to animate the "Box" (Thick Border) moving from word to word.
                # Standard \k cannot animate \bord.
                # We must split the Phrase into multiple Events (Time Slices).
                # Event 1 (Word 1 Duration): [Word1-Active] [Word2-Inactive] ...
                # Event 2 (Word 2 Duration): [Word1-Inactive] [Word2-Active] ...
                
                # Active Style: Yellow Text + Thick Border (5.0)
                # Inactive Style: White Text + Thin Border (0.0 or 2.0)
                
                active_color = self.render_opts.get('primary_color', '&H00FFFF')
                inactive_color = self.render_opts.get('secondary_color', '&HFFFFFF')
                active_bord = self.render_opts.get('outline_width', 5.0)
                inactive_bord = 0 # Clean look for inactive
                
                # We iterate through words to create ONE event per word interval
                # But we display the WHOLE phrase text every time.
                
                phrase_start = p['start']
                
                # Box Highlight v2.2 Strategy (Simulated Box via Thick Border)
                # User Requirement: "Green/Yellow Background Box" for active, "Yellow Font" for inactive.
                # Implementation:
                # Active: Text=Black, Border=Yellow (Thick) -> Looks like Highlighting.
                # Inactive: Text=Yellow, Border=Black (Normal).
                
                # Active Colors
                active_text_color = "&H000000" # Black
                active_box_color = "&H00FFFF"  # Yellow (Highlighter)
                active_border_size = 15        # Very Thick
                
                # Inactive Colors
                inactive_text_color = "&H00FFFF" # Yellow (Preserve Font Color)
                inactive_box_color = "&H000000"  # Black Border
                inactive_border_size = 2         # Normal
                
                phrase_start = p['start']
                
                for idx, active_word in enumerate(p['words']):
                    # Calculate timing
                    w_start = active_word['start']
                    if idx < len(p['words']) - 1:
                        evt_end = p['words'][idx+1]['start']
                    else:
                        evt_end = max(active_word['end'], p['end'])

                    start_fmt = self._format_time(w_start)
                    end_fmt = self._format_time(evt_end)
                    
                    # Build Text
                    text_parts = []
                    for w_idx, w in enumerate(p['words']):
                        space = " " if w_idx < len(p['words']) -1 else ""
                        
                        if w_idx == idx:
                            # ACTIVE WORD: Yellow Box (Border), Black Text
                            tags = f"{{\\1c{active_text_color}\\3c{active_box_color}\\bord{active_border_size}\\shad0}}"
                            # \shad0 ensures no shadow interferes with the "Box" look
                            text_parts.append(f"{tags}{w['word']}{{\\r}}{space}") 
                        else:
                            # INACTIVE WORD: Yellow Text, Black Border
                            tags = f"{{\\1c{inactive_text_color}\\3c{inactive_box_color}\\bord{inactive_border_size}\\shad1}}" 
                            text_parts.append(f"{tags}{w['word']}{space}")
                            
                    full_text = "".join(text_parts)
                    events.append(f"Dialogue: 0,{start_fmt},{end_fmt},Default,,0,0,0,,{full_text}")
                
                continue

            elif self.style == "box_highlight":
                # Box Style: Active word has Thick Border (Fake Box)
                # We cannot rely on standard \k for this since it only changes text color.
                # We must use explicit tags for each word state.
                # This breaks the "one line karaoke" paradigm? 
                # No, we can put tags inline: {\tag}Word{\tag}Next
                # BUT standard Karaoke players sweep time. 
                # To change border *exactly* when word starts, we need timing.
                # \k waits. 
                # Sequence: {\tags}Word{\kEtc} ? 
                # No, \k is consistent. 
                # The only way to animate styling *per word* in a single line is complex.
                # OR we use distinct events (Splitting the line).
                # Splitting is safer for "Box" effect.
                # BUT user wants "Simple Karaoke" usually.
                
                # Let's try the "Thick Border Mask" trick compatible with \k?
                # \k only animates \1c (Primary) and \2c (Secondary).
                # It does NOT animate \3c (Border).
                
                # Alternative: Use "Highlight" style logic but SWAP meanings.
                # Primary = Box Color? No, \1c is Text.
                
                # If we want to change Border Color, we need distinct events OR complex transforms \t.
                # {\t(start,end,\3c&H...)}
                # This is hard to generate perfectly.
                
                # SIMPLEST FIX for "Background": Use \4c (Shadow) as Box? 
                # `BorderStyle=3` is Opaque Box. `\4c` is box color.
                # But `BorderStyle=3` applies to whole line.
                
                # BACKTRACK to USER REQUEST: "kyk difoto" (Image 1: Blue Box). 
                # AND "via space".
                # To achieve reliable "Moving Box", we likely need line splitting or advanced \t tags.
                # Let's try a Hybrid: 
                # White Text. 
                # Active Word: Scale Up + Yellow Text (The previous implementation was close to Image 2).
                # User complaint: "yg di fill bukan text tp background".
                # This implies they want the box.
                
                # I will try to implement "Box" using \t transforms if possible, 
                # OR just revert to "High Contrast Text" if box is too hard.
                # But I must fix the SPACING.
                
                # Let's try to stick to "Highlight" style but fix the SPACING first.
                # And maybe tweak colors.
                
                pass # Replaced below logic
                
                parts = []
                last_end = p['start']
                for w in p['words']:
                     w_dur = int((w['end'] - w['start']) * 100)
                     gap_dur = int((w['start'] - last_end) * 100)
                     
                     if gap_dur > 0:
                         parts.append(f"{{\\k{gap_dur}}} ")
                     
                     # Highlight logic with SPACE
                     parts.append(f"{{\\k{w_dur}}}{w['word']} ") 
                     last_end = w['end']
                text_content = "".join(parts)
                
            else:
                 text_content = p['text']

            events.append(f"Dialogue: 0,{start_fmt},{end_fmt},Default,,0,0,0,,{text_content}")
            
        return header + "\n".join(events)

    def _generate_srt_fallback(self, phrases, output_path):
        """Generate SRT if ASS fails."""
        try:
            content = []
            for i, p in enumerate(phrases):
                start = self._format_time(p['start']).replace('.', ',')[:-1] + "0" # Fix format to HH:MM:SS,mmm
                end = self._format_time(p['end']).replace('.', ',')[:-1] + "0"
                content.append(f"{i+1}\n{start} --> {end}\n{p['text']}\n")
            
            Path(output_path).write_text("\n".join(content), encoding='utf-8')
            logger.warning(f"⚠️ Generated SRT fallback: {output_path}")
        except Exception as e:
            logger.error(f"❌ SRT Fallback failed: {e}")
