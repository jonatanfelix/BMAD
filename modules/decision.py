import logging

logger = logging.getLogger(__name__)

class DecisionEngine:
    def __init__(self, config):
        self.config = config
        self.strategy = config["settings"].get("framing_strategy", "AUTO_HYBRID")
        self.fallback_mode = config["settings"].get("fallback", {}).get("default_mode", "FIT_BLUR")

    def decide(self, audio_result, asd_result=None):
        """
        Decide final framing mode based on inputs.
        
        audio_result: dict from AudioProbe
        asd_result: dict from ASD (future)
        
        Returns: 'FIT_BLUR' | 'CROP_LEFT' | 'CROP_RIGHT' | 'CROP_CENTER' | 'ASD_TRACK'
        """
        logger.info(f"🤔 Deciding Strategy: {self.strategy}")
        
        if self.strategy == "FORCE_FIT_BLUR":
            return "FIT_BLUR"
            
        elif self.strategy == "FORCE_AUDIO":
            if audio_result.get("audio_spatial") and audio_result.get("confidence", 0) >= 0.5:
                side = audio_result["dominant_side"]
                if side == 'left': return "CROP_LEFT"
                if side == 'right': return "CROP_RIGHT"
            return self.fallback_mode

        elif self.strategy == "AUTO_HYBRID":
            # 1. Prefer Audio if strong signal
            if audio_result.get("audio_spatial") and audio_result.get("confidence", 0) >= 0.7:
                side = audio_result["dominant_side"]
                logger.info(f"👉 Decision: Audio Spatial ({side}) wins.")
                if side == 'left': return "CROP_LEFT"
                if side == 'right': return "CROP_RIGHT"
            
            # 2. Fallback to ASD (if implemented/enabled)
            # if asd_result and asd_result['valid']: ...
            
            # 3. Ultimate Fallback
            logger.info("👉 Decision: Fallback to FIT_BLUR.")
            return self.fallback_mode
            
        return self.fallback_mode
