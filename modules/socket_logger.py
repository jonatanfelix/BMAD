import logging
import socketio
import threading
import time
import queue
from pathlib import Path

def get_dashboard_url():
    """Get dashboard URL, reading port from runtime file if available."""
    # Try to read port from file
    port_file = Path(__file__).parent.parent / 'runtime' / 'dashboard_port.txt'
    if port_file.exists():
        try:
            port = int(port_file.read_text().strip())
            return f'http://localhost:{port}'
        except:
            pass
    return 'http://localhost:5000'  # Fallback

class SocketIOLogger(logging.Handler):
    """
    Logging Handler that emits logs via SocketIO client.
    Connects to local dashboard server with auto-reconnection.
    """
    def __init__(self, job_id, server_url=None):
        super().__init__()
        self.job_id = job_id
        self.server_url = server_url or get_dashboard_url()
        self.sio = socketio.Client(reconnection=True, reconnection_attempts=10)
        self.connected = False
        self.message_queue = queue.Queue(maxsize=100)
        self._shutdown = False
        
        # Setup socket events
        @self.sio.event
        def connect():
            self.connected = True
            self._drain_queue()
        
        @self.sio.event
        def disconnect():
            self.connected = False
        
        # Connect in background
        self.connect_thread = threading.Thread(target=self._connect_loop, daemon=True)
        self.connect_thread.start()
        
        # Queue processor
        self.queue_thread = threading.Thread(target=self._process_queue, daemon=True)
        self.queue_thread.start()

    def _connect_loop(self):
        """Keep trying to connect until successful, then monitor health."""
        backoff = 1
        while not self._shutdown:
            if not self.connected:
                try:
                    self.sio.connect(self.server_url, wait_timeout=5)
                    self.connected = True
                    backoff = 1  # Reset on success
                    # Start health monitor loop inside here or separately?
                    # Let's just loop here.
                except Exception as e:
                    time.sleep(min(backoff, 30))  # Max 30s backoff
                    backoff *= 2
            else:
                # Fix Bug #45: SocketIO Health Check
                # Ping every 30s to verify connection
                time.sleep(30)
                try:
                    # 'ping' event needs to be handled by server, or use transport check.
                    # Using dedicated 'ping' emit is safer if server supports it.
                    # If server doesn't support 'ping', this might be ignored.
                    # Standard socketio has heartbeat.
                    # But if we want APPLICATION LAYER check:
                    if self.sio.connected:
                        self.sio.emit('ping')
                    else:
                        self.connected = False # Trigger reconnect
                except Exception:
                    self.connected = False

    def _process_queue(self):
        """Process queued messages."""
        while not self._shutdown:
            try:
                msg = self.message_queue.get(timeout=1)
                if self.connected:
                    self._send_message(msg)
                else:
                    # Re-queue if not connected, but prevent infinite growth
                    if self.message_queue.qsize() >= 90:
                        try:
                            self.message_queue.get_nowait() # Drop oldest
                        except queue.Empty:
                            pass
                    
                    self.message_queue.put(msg)
            except queue.Empty:
                continue
            except Exception:
                pass

    def _drain_queue(self):
        """Send all queued messages after reconnection."""
        while not self.message_queue.empty():
            try:
                msg = self.message_queue.get_nowait()
                self._send_message(msg)
            except:
                break

    def _send_message(self, payload):
        """Send a single message to the server."""
        try:
            # Check if this is a state event
            if payload.get('_event_type') == 'worker_state':
                # Remove the internal marker
                payload_copy = dict(payload)
                payload_copy.pop('_event_type', None)
                self.sio.emit('worker_state', payload_copy)
            else:
                # Regular log message
                self.sio.emit('worker_log', payload)
                
                # Extract progress if present
                if '%' in payload.get('message', ''):
                    self._emit_progress(payload['message'])
        except Exception:
            pass

    def _emit_progress(self, message):
        """Extract and emit progress percentage."""
        parts = message.split()
        for p in parts:
            if '%' in p:
                val = ''.join(filter(str.isdigit, p))
                if val:
                    stage = 'PROCESSING'
                    msg_lower = message.lower()
                    if 'render' in msg_lower:
                        stage = 'RENDER'
                    elif 'transcrib' in msg_lower:
                        stage = 'TRANSCRIBE'
                    elif 'download' in msg_lower:
                        stage = 'DOWNLOAD'
                    elif 'analyz' in msg_lower or 'rank' in msg_lower:
                        stage = 'ANALYZE'
                    elif 'subtitle' in msg_lower:
                        stage = 'SUBTITLE'
                    
                    self.sio.emit('worker_progress', {
                        'job_id': self.job_id,
                        'stage': stage,
                        'progress': int(val)
                    })
                    break

    def emit_state(self, status, url='', extra=None):
        """Emit job state change (START, COMPLETED, FAILED)."""
        data = {
            'job_id': self.job_id,
            'status': status,
            'url': url,
            'timestamp': time.strftime('%H:%M:%S'),
            '_event_type': 'worker_state'  # Mark this as a state event
        }
        if extra:
            data.update(extra)
        
        # Try to emit immediately if connected
        if self.connected:
            try:
                self.sio.emit('worker_state', data)
                return
            except Exception:
                pass
        
        # Otherwise queue it (will be sent when connected)
        try:
            # Add to queue with high priority (state events are important)
            self.message_queue.put_nowait(data)
        except queue.Full:
            pass  # If queue full, drop (shouldn't happen for state events)

    def emit(self, record):
        """Log handler emit - queue the message."""
        try:
            msg = self.format(record)
            payload = {
                'job_id': self.job_id,
                'level': record.levelname,
                'message': msg,
                'timestamp': time.strftime('%H:%M:%S')
            }
            
            # Queue message (non-blocking)
            try:
                self.message_queue.put_nowait(payload)
            except queue.Full:
                pass  # Drop oldest if full
                
        except Exception:
            self.handleError(record)

    def close(self):
        """Clean shutdown."""
        self._shutdown = True
        if self.connected:
            try:
                self.sio.disconnect()
            except:
                pass
        super().close()


def create_job_logger(job_id, job_dir, server_url='http://localhost:5000'):
    """
    Factory function to create a logger with both file and socket handlers.
    Returns (logger, socket_handler) tuple.
    """
    logger = logging.getLogger(f'job_{job_id}')
    logger.setLevel(logging.DEBUG)
    logger.handlers = []  # Clear existing handlers
    
    # File handler
    log_file = job_dir / 'job.log'
    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
    logger.addHandler(file_handler)
    
    # Socket handler
    socket_handler = SocketIOLogger(job_id, server_url)
    socket_handler.setLevel(logging.DEBUG)  # Changed from INFO to DEBUG for detailed logs
    socket_handler.setFormatter(logging.Formatter('%(message)s'))
    logger.addHandler(socket_handler)
    
    return logger, socket_handler
