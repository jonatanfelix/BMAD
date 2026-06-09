import cv2
import numpy as np
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

class FramingAnalyzer:
    def __init__(self, model_path, score_threshold=0.7, nms_threshold=0.3, top_k=5000):
        self.model_path = str(model_path)
        if not Path(self.model_path).exists():
             raise FileNotFoundError(f"YuNet model not found at: {self.model_path}")

        self.detector = cv2.FaceDetectorYN.create(
            self.model_path, "", (320, 320), 
            score_threshold, nms_threshold, top_k
        )

    def analyze(self, video_path, sampling_rate=1.0):
        """
        Analyze video to determine framing mode.
        Returns: "PODCAST_DUAL" or "SINGLE_CENTER"
        """
        video_path = str(video_path)
        cap = None
        try:
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                 raise RuntimeError(f"Cannot open video: {video_path}")
    
            fps = cap.get(cv2.CAP_PROP_FPS)
            frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            # Ensure minimal interval of 1
            sample_interval = max(1, int(fps / sampling_rate))
            
            logger.info(f"🔍 Analyzing framing: {Path(video_path).name} (FPS: {fps:.2f}, Width: {frame_width})")
            
            detections = []
            frame_idx = 0
            frames_processed = 0
            
            # Analyze first 60 seconds max to save time? Or full video? 
            # Spec says "Sample 1 fps", implies full video or representative sample.
            # Let's cap at 30 seconds for performance if video is long.
            max_analyze_frames = 30 * fps 
    
            while cap.isOpened() and frame_idx < max_analyze_frames:
                ret, frame = cap.read()
                if not ret: break
                
                if frame_idx % sample_interval == 0:
                    h, w, _ = frame.shape
                    # YuNet requires setting input size matching frame
                    self.detector.setInputSize((w, h))
                    faces = self.detector.detect(frame)
                    
                    face_list = []
                    separation = None
                    
                    # faces[1] contains detections if faces[0] (ret) is True? 
                    # OpenCV docs: detect returns (ret, faces)
                    # where faces is float32[n_faces, 15]
                    
                    if faces[1] is not None:
                        for face in faces[1]:
                            # coords are float
                            x, y, fw, fh, conf = face[:5]
                            face_list.append({"x": x, "conf": conf})
                        
                        if len(face_list) >= 2:
                            x_coords = [f["x"] for f in face_list]
                            # Normalized separation
                            separation = abs(max(x_coords) - min(x_coords)) / frame_width
                    
                    detections.append({
                        "frame_idx": frame_idx,
                        "face_count": len(face_list),
                        "separation": separation
                    })
                    frames_processed += 1
                    
                frame_idx += 1
        finally:
            if cap:
                cap.release()
        
        # Robust Decision Logic
        face_counts = [d["face_count"] for d in detections]
        separations = [d["separation"] for d in detections if d["separation"] is not None]
        
        median_count = np.median(face_counts) if face_counts else 0
        median_sep = np.median(separations) if separations else 0
        
        logger.info(f"📊 Stats: Median Faces={median_count}, Median Sep={median_sep:.2f} (sampled {frames_processed} frames)")
        
        if median_count >= 2 and median_sep > 0.35:
             logger.info("👉 Result: PODCAST_DUAL")
             return "PODCAST_DUAL"
        
        logger.info("👉 Result: SINGLE_CENTER")
        return "SINGLE_CENTER"
