import yt_dlp
info = yt_dlp.YoutubeDL({'quiet': True, 'format': 'worstvideo[ext=mp4]+worstaudio[ext=m4a]/worst[ext=mp4]'}).extract_info('https://www.youtube.com/watch?v=WQEdmaIkjFY', download=False)
print(f"Duration: {info.get('duration')}s, Audio/Video File: {info.get('filesize_approx', info.get('filesize', 'Unknown'))} bytes")
