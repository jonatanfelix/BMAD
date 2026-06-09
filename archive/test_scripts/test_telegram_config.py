import os
import sys
from dotenv import load_dotenv, find_dotenv
import telebot

# Load env
load_dotenv(find_dotenv(usecwd=True))

token = os.environ.get("TELEGRAM_BOT_TOKEN")
chat_id = os.environ.get("TELEGRAM_CHAT_ID")

print(f"DEBUG: Raw Token from Env: '{token}'")
print(f"DEBUG: Token Repr: {repr(token)}")
print(f"DEBUG: Chat ID: {chat_id}")

if not token:
    print("ERROR: Token is None or Empty")
    sys.exit(1)

try:
    print("Attempting to initialize TeleBot...")
    bot = telebot.TeleBot(token)
    print("✅ TeleBot initialized successfully.")
    
    # Try getMe to verify validity
    print("Attempting getMe()...")
    me = bot.get_me()
    print(f"✅ Auto-Generated Bot Info: ID={me.id}, Name={me.first_name}, Username={me.username}")

except Exception as e:
    print(f"❌ ERROR: {e}")
    import traceback
    traceback.print_exc()
