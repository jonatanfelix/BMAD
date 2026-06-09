import requests

url = "http://localhost:5000/submit"
data = {
    "url": "https://www.youtube.com/watch?v=h4gURfwBr4c",
    "provider": "groq"
}

try:
    resp = requests.post(url, data=data)
    print(f"Status: {resp.status_code}")
    print(resp.text)
except Exception as e:
    print(f"Failed: {e}")
