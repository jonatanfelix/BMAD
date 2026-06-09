import logging
import threading
import time
from pathlib import Path

try:
    import telebot
    from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, Message
except Exception:  # pragma: no cover
    telebot = None
    InlineKeyboardMarkup = None
    InlineKeyboardButton = None
    Message = None

logger = logging.getLogger("modules.bot_manager")

class BotManager:
    """
    Centralized Manager for the BMAD Telegram Bot.
    Handles:
    - Persistent polling (background thread)
    - Global commands (/status, /upload)
    - Callback routing for interactive approvals
    - Log forwarding
    """
    def __init__(self, token, chat_id, job_store=None, queue_manager=None, submit_job_callback=None):
        if telebot is None:
            raise ImportError(
                "Telegram bot dependencies not installed. Install pyTelegramBotAPI (telebot) to use BotManager."
            )
        self.token = token
        self.chat_id = chat_id  # Primary admin chat ID
        self.job_store = job_store
        self.queue_manager = queue_manager
        self.submit_job_callback = submit_job_callback # Function to call for /upload
        
        self.bot = telebot.TeleBot(token, threaded=False) # Threaded=False because we run infinity_polling in OUR thread
        self.is_running = False
        self.polling_thread = None
        
        # State for Approval Callbacks
        # Map: message_id -> threading.Event (or Future-like object)
        # OR Map: message_id -> callback_function
        self.pending_approvals = {} 
        self.approval_results = {} # message_id -> "approve" | "reject"

        # Register Handlers
        self._register_handlers()

    def _register_handlers(self):
        # DEBUG: Log all incoming messages to trace Chat ID
        @self.bot.message_handler(func=lambda m: True, content_types=['text', 'photo', 'video', 'document'], priority=-1)
        def debug_logger(message):
            logger.info(f"📨 RECV MSG: '{message.text}' from ChatID={message.chat.id} (Expected={self.chat_id})")
            # Continue to other handlers? Telebot stops at first match unless continues?
            # Actually, standard Telebot stops. So we should NOT use return here, 
            # BUT we can't 'pass through' easily in basic telebot without middlewares.
            # Instead, let's just log inside the specific handlers or use a Middleware if possible.
            # Simpler: Just rely on handlers below. Removing this generic blocker.
            pass

        @self.bot.message_handler(commands=['start', 'help'])
        def send_welcome(message):
            if str(message.chat.id) != str(self.chat_id): return # Security check
            self.bot.reply_to(message, "🎬 **BMAD Bot Active**\n\nCommands:\n/status - Check queue & jobs\n/upload <url> - Submit job")

        @self.bot.message_handler(commands=['status'])
        def handle_status(message):
            if str(message.chat.id) != str(self.chat_id): return
            self._handle_status_command(message)

        @self.bot.message_handler(commands=['upload'])
        def handle_upload(message):
            if str(message.chat.id) != str(self.chat_id): return
            self._handle_upload_command(message)

        @self.bot.callback_query_handler(func=lambda call: True)
        def handle_query(call):
            self._handle_callback(call)

    def start(self):
        """Start polling in a background thread."""
        if self.is_running: return
        self.is_running = True
        print("!!! DEBUG: BotManager.start() called - Spawning Thread !!!")
        self.polling_thread = threading.Thread(target=self._poll_loop, daemon=True, name="TeleBot-Poll")
        self.polling_thread.start()
        logger.info("🤖 Telegram Bot Manager Started")
        
        # Send startup message
        try:
            self.bot.send_message(self.chat_id, "🚀 **BMAD System Online**\nReady for commands.")
        except Exception as e:
            logger.warning(f"Failed to send startup msg: {e}")
        
        # Register Commands Menu
        self.setup_commands()

    def setup_commands(self):
        """Register commands with Telegram to show in the menu."""
        try:
            commands = [
                telebot.types.BotCommand("status", "Check system queue & active jobs"),
                telebot.types.BotCommand("upload", "Submit YouTube URL: /upload <url>"),
                telebot.types.BotCommand("help", "Show help message"),
                telebot.types.BotCommand("start", "Start the bot")
            ]
            self.bot.set_my_commands(commands)
            logger.info("✅ Telegram Commands Registered")
        except Exception as e:
            logger.error(f"Failed to register commands: {e}")

    def _poll_loop(self):
        while self.is_running:
            try:
                self.bot.infinity_polling(timeout=10, long_polling_timeout=20)
            except Exception as e:
                logger.error(f"Bot polling error: {e}")
                time.sleep(5)

    def stop(self):
        self.is_running = False
        self.bot.stop_polling()

    # --- Command Logic ---

    def _handle_status_command(self, message):
        """Handle /status"""
        try:
            msg = "📊 **System Status**\n\n"
            
            # Active Jobs (we need a way to get active jobs from app.py, maybe passing 'active_jobs' dict?)
            # Alternatively, job_store has all jobs. We can filter 'status' = 'running'.
            # Ideally, app.py should pass a 'get_status_callback' or we expose data structures.
            
            # For now, let's assume we can query job_store or we rely on queue_manager
            stats = self.get_system_stats() # Helper to get text
            msg += stats
            
            self.bot.reply_to(message, msg, parse_mode='Markdown')
        except Exception as e:
            self.bot.reply_to(message, f"❌ Error getting status: {e}")

    def _handle_upload_command(self, message):
        """Handle /upload <url>"""
        try:
            text = message.text.split()
            if len(text) < 2:
                self.bot.reply_to(message, "⚠️ Usage: `/upload <youtube_url>`")
                return
            
            url = text[1]
            if "youtube.com" not in url and "youtu.be" not in url:
                self.bot.reply_to(message, "⚠️ Invalid URL. Must be YouTube.")
                return

            self.bot.reply_to(message, f"📥 Submitting: {url}...")
            
            # Trigger App Logic
            if self.submit_job_callback:
                job_id = self.submit_job_callback(url, chat_id=message.chat.id)
                self.bot.send_message(message.chat.id, f"✅ Job Started: `{job_id}`\nLogs will follow...")
            else:
                self.bot.reply_to(message, "❌ Submit logic not connected.")

        except Exception as e:
            self.bot.reply_to(message, f"❌ Upload failed: {e}")

    def _handle_callback(self, call):
        """Handle Approve/Reject buttons."""
        msg_id = call.message.message_id
        action = call.data
        
        logger.info(f"📩 Bot Callback: {action} for Msg {msg_id}")
        
        # 1. Answer Callback (stop loading animation)
        self.bot.answer_callback_query(call.id, f"Action: {action}")
        
        # 2. Update Message UI
        new_text = f"{call.message.caption}\n\n✅ APPROVED" if action == 'approve' else f"{call.message.caption}\n\n❌ REJECTED"
        try:
            self.bot.edit_message_caption(
                caption=new_text,
                chat_id=self.chat_id,
                message_id=msg_id,
                reply_markup=None
            )
        except Exception as e:
            logger.warning(f"Failed to edit caption: {e}")

        # 3. Notify Waiting Threads
        # We store the result so wait_for_approval can find it
        self.approval_results[msg_id] = action
        
        # If there's an Event waiting, set it.
        if msg_id in self.pending_approvals:
            self.pending_approvals[msg_id].set()

    # --- Integration Methods ---

    def send_log(self, chat_id, message):
        """Send a log message to the user (fire and forget)."""
        if not self.is_running: return
        try:
            # Avoid spamming? maybe buffer?
            # For now, distinct messages.
            self.bot.send_message(chat_id, f"`{message}`", parse_mode='Markdown')
        except Exception as e:
            pass 

    def request_approval(self, video_path, caption="Approval Required"):
        """
        Sends video and returns a Future-like object (Event + Result Container).
        This is called by runner.py (via a proxy/wrapper).
        Blocks? NO. runner.py should block itself.
        Here we send and setup the wait mechanism.
        """
        if not Path(video_path).exists():
            return None, "File missing"

        try:
            # We reuse the logic from telegram_bot.py for sending/compressing?
            # Or assume we just send it here.
            # Let's keep it simple: Raw send for now, assume compression handled by caller or simple check
            with open(video_path, 'rb') as video:
                markup = InlineKeyboardMarkup()
                markup.row_width = 2
                markup.add(
                    InlineKeyboardButton("✅ Upload", callback_data="approve"),
                    InlineKeyboardButton("❌ Discard", callback_data="reject")
                )
                
                msg = self.bot.send_video(
                    self.chat_id, 
                    video, 
                    caption=caption,
                    reply_markup=markup,
                    timeout=300
                )
                
                # Setup Wait Event
                event = threading.Event()
                self.pending_approvals[msg.message_id] = event
                return msg.message_id, event

        except Exception as e:
            logger.error(f"Failed to req approval: {e}")
            return None, str(e)

    def get_approval_result(self, message_id):
        return self.approval_results.get(message_id)

    def set_system_stats_callback(self, callback):
        self.get_system_stats = callback
