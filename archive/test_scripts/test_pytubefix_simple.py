from pytubefix import YouTube
from pytubefix.cli import on_progress
import time

url = "https://www.youtube.com/watch?v=Dz9NsO9whpg"
start = time.time()

print(f"Testing pytubefix download for {url}...")

def progress(stream, chunk, bytes_remaining):
    total_size = stream.filesize
    bytes_downloaded = total_size - bytes_remaining
    pct = (bytes_downloaded / total_size) * 100
    print(f"Downloaded: {pct:.1f}%")

try:
    yt = YouTube(url, on_progress_callback=progress)
    print(f"Title: {yt.title}")
    
    stream = yt.streams.filter(progressive=True, file_extension='mp4').order_by('resolution').desc().first()
    if not stream:
        stream = yt.streams.filter(file_extension='mp4').order_by('resolution').desc().first()
        
    print(f"Stream: {stream}")
    if stream:
        stream.download(filename="pytube_test.mp4")
        print(f"Download complete in {time.time() - start:.2f}s")
    else:
        print("No suitable stream found")

except Exception as e:
    print(f"Error: {e}")
