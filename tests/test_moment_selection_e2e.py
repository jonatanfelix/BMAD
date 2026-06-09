import unittest
import json
import os
from pathlib import Path

class TestMomentSelectionE2E(unittest.TestCase):
    def test_job_artifacts(self):
        job_dir = Path("runtime/jobs/job_001")

        if str(os.environ.get("BMAD_RUN_INTEGRATION", "")).lower() not in ("1", "true", "yes"):
            self.skipTest("Integration test disabled (set BMAD_RUN_INTEGRATION=1 to run)")

        if not job_dir.exists():
            self.skipTest("runtime/jobs/job_001 not present")
        
        # 1. Check moments.json
        moments_path = job_dir / "moments.json"
        self.assertTrue(moments_path.exists(), "moments.json not found")
        
        data = json.loads(moments_path.read_text(encoding='utf-8'))
        self.assertIn("method", data)
        self.assertIn("moments", data)
        self.assertTrue(len(data["moments"]) > 0)
        
        # Check structure of top moment
        top = data["moments"][0]
        self.assertIn("start", top)
        self.assertIn("end", top)
        self.assertIn("viral_score", top)
        
        # 2. Check output video
        output_path = job_dir / "output_vertical.mp4"
        self.assertTrue(output_path.exists(), "Output video not found")
        
        print(f"\n✅ E2E Verification Passed!")
        print(f"   Method Used: {data['method']}")
        print(f"   Top Moment Reason: {top.get('reason')}")

if __name__ == '__main__':
    unittest.main()
