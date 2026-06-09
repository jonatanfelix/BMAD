

import threading
import time
from pathlib import Path
import logging

def writer_task(path, stop_event):
    # Setup logger like in utils.py
    logger = logging.getLogger("test_lock")
    fh = logging.FileHandler(path, mode='a', encoding='utf-8')
    logger.addHandler(fh)
    logger.setLevel(logging.INFO)
    
    count = 0
    while not stop_event.is_set():
        logger.info(f"Writing line {count}")
        time.sleep(0.1) # Simulate work
        count += 1
    
    fh.close()

def reader_task(path, stop_event):
    failures = 0
    successes = 0
    while not stop_event.is_set():
        try:
            # Simulate ui/app.py reading
            content = path.read_text(encoding='utf-8', errors='ignore')
            successes += 1
        except Exception as e:
            print(f"Read failed: {e}")
            failures += 1
        time.sleep(0.1)
    
    print(f"Reader Result: {successes} Success, {failures} Failed")

if __name__ == "__main__":
    test_file = Path("test_lock.log")
    if test_file.exists(): test_file.unlink()
    
    stop_adj = threading.Event()
    
    t1 = threading.Thread(target=writer_task, args=(test_file, stop_adj))
    t2 = threading.Thread(target=reader_task, args=(test_file, stop_adj))
    
    print("Starting Writer and Reader...")
    t1.start()
    time.sleep(0.5) # Let writer start
    t2.start()
    
    time.sleep(3)
    stop_adj.set()
    
    t1.join()
    t2.join()
    
    if test_file.exists(): test_file.unlink()
    print("Locked test done.")
