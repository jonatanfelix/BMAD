# BMAD Video Shorts Automation System - Full Project Report
**Version:** 3.0 (Feature Complete)
**Date:** 2026-01-25
**Status:** Operational (Single-Run Mode)

## 1. Project Overview
BMAD is a fully automated pipeline designed to convert long-form YouTube videos into viral-style vertical shorts (9:16). It leverages AI for moment selection, intelligent framing logic, and high-performance rendering.

### Key Capabilities
- **AI Moment Selection**: Uses Gemini 1.5 Flash (with fallback) to pick the most viral segment.
- **Smart Framing (Auto-Hybrid)**: Detects faces (YuNet) and switches between "Focus Crop" (Single Person) and "Stacked Layout" (Podcasts) dynamically.
- **Advanced Subtitles (v2.2)**: Generates karaoke-style subtitles with "Highlighter Box" animation.
- **Resilient Pipeline**: State-managed execution (resume interrupted jobs) with exponential backoff on API failures.

---

## 2. Directory Structure & Files
The project is organized relative to root: `BMAD/`

### A. Configuration (`/config`)
| File | Description |
| :--- | :--- |
| `app_config.yaml` | Main settings (Paths, Gemini Model, Framing Thresholds, Subtitle Styles). |
| `whisper_config.json` | Optimized settings for `faster-whisper` transcription. |

### B. Core Modules (`/modules`)
| Module | Functionality | Status |
| :--- | :--- | :--- |
| **`runner.py`** | **Orchestrator**. Manages the pipeline state loop, loads config, and executes stages sequentially. | ✅ Active |
| `downloader.py` | Wrapper for `yt-dlp`. Handles reliable video downloading with retries. | ✅ Stable |
| `audio_extractor.py` | simple FFmpeg wrapper to extract `.wav` for analysis. | ✅ Stable |
| `transcriber.py` | Uses `faster-whisper` to generate JSON transcripts with precise word-level timestamps. | ✅ Stable |
| `framing_analyzer.py` | Uses OpenCV `YuNet` to detect faces and determine if video is "Single" or "Dual" subject. | ✅ Stable |
| `audio_probe.py` | Analyzes spatial audio (Left/Right channel activity) to assist framing decisions. | ✅ v1.1 |
| `decision.py` | `AUTO_HYBRID` logic. Combines Visual (Face) + Audio cues to pick the best framing strategy. | ✅ v1.1 |
| **`moment_selector.py`** | **Local Pre-Filter**. Analyzes Loudness/Density to pick candidates (Fast, no API). | ✅ v2.5 |
| **`gemini_ranker.py`** | **AI Ranker**. Sends candidates to Gemini API to score viral potential (with Retry/Fallback). | ✅ v2.5 |
| `gemini_analyzer.py` | (Legacy) Previous v1.0 AI implementation. Kept for reference. | ⚠️ Deprecated |
| `subtitle_generator.py` | Generates `.ass` subtitles with sophisticated styling (Highlighter Box, Karaoke timing). | ✅ v2.2 |
| `renderer.py` | FFmpeg complex filter builder. Renders final video with NVENC (GPU) acceleration. | ✅ Stable |
| `utils.py` | Cross-module utilities: Logging (File+Console) and State Management (`state.json`). | ✅ Stable |

### C. Testing & Verification (`/tests`)
| Test File | Scope |
| :--- | :--- |
| `test_modules.py` | Unit tests for Downloader, Audio, Framing, Transcriber. |
| `test_v1_1.py` | Unit tests for Audio Probe and Decision logic. |
| `test_subtitle_gen.py` | Verification of ASS formatting and Highlight styles. |
| `test_moment_selector.py` | Unit tests for Pre-Filter logic. |
| `test_gemini_ranker.py` | Unit tests for API Prompt construction and Fallback logic. |
| `test_moment_selection_e2e.py` | End-to-End verification of the Moment Selection pipeline. |

---

## 3. Workflow Summary (Current v3.0)
1.  **Input**: User runs `python runner.py` (Currently hardcoded/single input).
2.  **Moment Selection**:
    - **Stage 1**: Local Pre-Filter picks 15 loud/dense segments.
    - **Stage 2**: Gemini AI ranks Top 5 (or downgrades to Local score if Limit hit).
3.  **Refinement**:
    - **Audio Probe**: Checks if audio is stereo-split (Podcast).
    - **Framing Analysis**: Checks face count (1 vs 2).
    - **Decision**: Decides `STACKED`, `CROP`, or `FIT_BLUR`.
4.  **Synthesis**:
    - Transcribes the *trimmed* clip.
    - Generates subtitles with "Highlighter" style.
    - Renders final vertical video (`output_vertical.mp4`).

## 4. Next Steps (Roadmap)
- [ ] **Phase 4 (Automation)**: Implement `queue_manager.py` and CLI args (`--queue`) for batch processing.
- [ ] **Phase 5 (Cloud/Optimize)**: Dockerize for easy deployment.
