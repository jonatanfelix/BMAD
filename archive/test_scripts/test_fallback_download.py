import logging
import sys
from pathlib import Path


def main() -> int:
    # Setup simple logging to stdout
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    logger = logging.getLogger("test_downloader")

    # Add module path (historical)
    sys.path.append(r"c:\Users\jonatan\Downloads\autoclip.up\BMAD")

    try:
        from modules.downloader import download_video
    except ImportError as e:
        logger.error(f"Import failed: {e}")
        return 1

    url = "https://www.youtube.com/watch?v=N5WrSbcek_o"
    output_dir = Path("test_fallback_output")

    logger.info(f"Testing download for: {url}")
    logger.info(f"Output dir: {output_dir.absolute()}")

    try:
        result = download_video(url, output_dir, max_retries=1, job_logger=logger)
        logger.info(f"Result: {result}")
        return 0
    except Exception as e:
        logger.error(f"Test failed with error: {e}")
        import traceback

        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
