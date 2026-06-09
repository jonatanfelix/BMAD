
from pytubefix import YouTube
import sys
import os

url = "https://www.youtube.com/watch?v=Dz9NsO9whpg"
output_path = "debug_download"

if not os.path.exists(output_path):
    os.makedirs(output_path)

print(f"Attempting to download {url}...")

try:
    yt = YouTube(url)
    print(f"Title: {yt.title}")
    stream = yt.streams.filter(progressive=True, file_extension='mp4').order_by('resolution').desc().first()
    if not stream:
        stream = yt.streams.filter(file_extension='mp4').order_by('resolution').desc().first()
    
    if stream:
        print(f"Found stream: {stream}")
        stream.download(output_path=output_path, filename="debug_test.mp4")
        print("Download complete!")
    else:
        print("No stream found.")

except Exception as e:
    print(f"Error: {e}")
