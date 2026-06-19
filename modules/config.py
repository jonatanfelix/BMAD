from typing import Dict, Any, Optional
import logging
import copy

logger = logging.getLogger("modules.config")

class ConfigValidator:
    """Validates runtime configuration overrides."""
    
    VALID_PROVIDERS = ["gemini_cli", "groq", "gemini", "local", "9router"]
    
    @staticmethod
    def validate(options: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validate and sanitize options dictionary.
        Returns cleaned dictionary or raises ValueError.
        """
        validated = {}
        
        # 1. Provider
        if "provider" in options:
            provider = options["provider"].lower()
            if provider not in ConfigValidator.VALID_PROVIDERS:
                raise ValueError(f"Invalid provider: {provider}. Must be one of {ConfigValidator.VALID_PROVIDERS}")
            validated["provider"] = provider
            
        # 2. YouTube Profile
        if "youtube_profile" in options:
            import os
            raw_profile = options.get("youtube_profile")
            profile = str(raw_profile).strip() if raw_profile is not None else ""

            # Treat null-like placeholders as "not provided".
            if profile and profile.lower() not in ("none", "null"):
                # Fix Bug #95: Validate Profile Path
                if (os.path.sep in profile or "/" in profile) and not os.path.exists(profile):
                    raise ValueError(f"YouTube profile/cookies path not found: {profile}")
                validated["youtube_profile"] = profile
            
        # 3. Clips Count (if supported/passed)
        if "clips_count" in options:
            try:
                count = int(options["clips_count"])
                if count < 1: raise ValueError("Min 1 clip")
                # Fix Bug #89: No Upper Bound Validation
                if count > 20: raise ValueError("Max 20 clips allowed")
                validated["clips_count"] = count
            except (ValueError, TypeError):
                # Warn but execute default? Or strict fail?
                # Strict fail is safer for debugging
                raise ValueError(f"Invalid clips_count: {options.get('clips_count')}")

        # 3b. clips_per_video (runtime queue/CLI override)
        if "clips_per_video" in options:
            try:
                cpv = int(options["clips_per_video"])
                if cpv < 1:
                    raise ValueError("Min 1 clip")
                if cpv > 20:
                    raise ValueError("Max 20 clips allowed")
                validated["clips_per_video"] = cpv
            except (ValueError, TypeError):
                raise ValueError(f"Invalid clips_per_video: {options.get('clips_per_video')}")
                
        # 4. Language (if passed)
        if "language" in options:
            validated["language"] = str(options["language"])

        return validated

class ConfigMerger:
    """Merges overrides into base configuration."""
    
    @staticmethod
    def merge(base_config: Dict[str, Any], overrides: Dict[str, Any]) -> Dict[str, Any]:
        """
        Deep merge options into base settings structure.
        Mapping logic lives here.
        """
        # Deep copy to avoid mutating cache
        config = copy.deepcopy(base_config)
        
        # Ensure sections exist
        if "settings" not in config: config["settings"] = {}
        if "moment_selection" not in config["settings"]: config["settings"]["moment_selection"] = {}
        if "youtube" not in config: config["youtube"] = {}
        
        # 1. Provider -> settings.moment_selection.provider
        if "provider" in overrides:
            config["settings"]["moment_selection"]["provider"] = overrides["provider"]
            
        # 2. YouTube Profile -> youtube.active_profile
        if "youtube_profile" in overrides:
            raw_profile = overrides.get("youtube_profile")
            profile = str(raw_profile).strip() if raw_profile is not None else ""
            if profile and profile.lower() not in ("none", "null"):
                config["youtube"]["active_profile"] = profile
            
        # 3. Language -> settings.transcription.language (Example mapping)
        if "language" in overrides:
             if "transcription" not in config["settings"]: config["settings"]["transcription"] = {}
             config["settings"]["transcription"]["language"] = overrides["language"]
             
        # 4. Clips Count -> settings.moment_selection.top_k (Example)
        if "clips_count" in overrides:
             config["settings"]["moment_selection"]["top_k"] = overrides["clips_count"]

        # 4b. clips_per_video -> settings.moment_selection.output.clips_per_video
        # Also mirror to max_clips_per_video for compatibility with existing config keys.
        if "clips_per_video" in overrides:
             if "output" not in config["settings"]["moment_selection"]:
                 config["settings"]["moment_selection"]["output"] = {}
             cpv = int(overrides["clips_per_video"])
             config["settings"]["moment_selection"]["output"]["clips_per_video"] = cpv
             config["settings"]["moment_selection"]["output"]["max_clips_per_video"] = cpv

        # Fix Bug #43: Config Merge Validation
        # Validate critical merged fields
        ms = config.get("settings", {}).get("moment_selection", {})
        if "provider" in ms and ms["provider"] not in ConfigValidator.VALID_PROVIDERS:
             # Fallback or strict error? Strict error is safer to prevent undefined behavior
             raise ValueError(f"Invalid merged provider: {ms['provider']}")

        return config
