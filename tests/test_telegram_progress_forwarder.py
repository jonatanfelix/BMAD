import json
from pathlib import Path


def _write_config(root: Path) -> None:
    cfg = root / "config" / "app_config.yaml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(
        """
settings:
  telegram_progress:
    enabled: true
    bot_token: 8706805537:AAH9AkwQyAnRhNE9BUdWM98dIysfApP0nYc
    chat_id: '1371399713'
    interval_sec: 1
    max_lines_per_message: 2
    files:
      - runtime/logs/worker.log.out.log
      - runtime/logs/worker.log.err.log
""".strip()
        + "\n",
        encoding="utf-8",
    )


def test_forward_once_can_start_at_end_without_sending_history(tmp_path):
    from modules.telegram_progress_forwarder import TelegramProgressForwarder

    cfg = tmp_path / "config" / "app_config.yaml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(
        """
settings:
  telegram_progress:
    enabled: true
    bot_token: 8706805537:AAH9AkwQyAnRhNE9BUdWM98dIysfApP0nYc
    chat_id: '1371399713'
    interval_sec: 1
    start_at_end: true
    files:
      - runtime/logs/worker.log.out.log
""".strip()
        + "\n",
        encoding="utf-8",
    )
    logs = tmp_path / "runtime" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_file = logs / "worker.log.out.log"
    log_file.write_text("old 1\nold 2\n", encoding="utf-8")

    sent = []
    forwarder = TelegramProgressForwarder(bmad_root=tmp_path)
    result = forwarder.forward_once(send_func=lambda token, chat_id, text, **kwargs: sent.append(text) or True)

    assert result["sent_messages"] == 0
    log_file.write_text("old 1\nold 2\nnew 3\n", encoding="utf-8")
    result2 = forwarder.forward_once(send_func=lambda token, chat_id, text, **kwargs: sent.append(text) or True)
    assert result2["sent_messages"] == 1
    assert any("new 3" in msg for msg in sent)


def test_forward_once_sends_new_log_lines_and_updates_offsets(tmp_path):
    from modules.telegram_progress_forwarder import TelegramProgressForwarder

    _write_config(tmp_path)
    logs = tmp_path / "runtime" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "worker.log.out.log").write_text("line 1\nline 2\nline 3\n", encoding="utf-8")
    (logs / "worker.log.err.log").write_text("err 1\n", encoding="utf-8")

    sent = []

    forwarder = TelegramProgressForwarder(bmad_root=tmp_path)
    result = forwarder.forward_once(send_func=lambda token, chat_id, text, **kwargs: sent.append(text) or True)

    assert result["sent_messages"] == 3
    assert any("line 1" in msg and "line 2" in msg for msg in sent)
    assert any("line 3" in msg for msg in sent)
    assert any("err 1" in msg for msg in sent)

    state = json.loads(forwarder.state_file.read_text(encoding="utf-8"))
    assert str(logs / "worker.log.out.log") in state["files"]
    assert str(logs / "worker.log.err.log") in state["files"]


def test_forward_once_only_sends_appended_lines_and_handles_truncation(tmp_path):
    from modules.telegram_progress_forwarder import TelegramProgressForwarder

    _write_config(tmp_path)
    logs = tmp_path / "runtime" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    out_log = logs / "worker.log.out.log"
    err_log = logs / "worker.log.err.log"
    out_log.write_text("line 1\n", encoding="utf-8")
    err_log.write_text("err 1\n", encoding="utf-8")

    sent = []
    forwarder = TelegramProgressForwarder(bmad_root=tmp_path)
    forwarder.forward_once(send_func=lambda token, chat_id, text, **kwargs: sent.append(text) or True)

    sent.clear()
    out_log.write_text("line 2\n", encoding="utf-8")
    err_log.write_text("err 1\nerr 2\n", encoding="utf-8")
    result = forwarder.forward_once(send_func=lambda token, chat_id, text, **kwargs: sent.append(text) or True)

    assert result["sent_messages"] == 2
    assert any("line 2" in msg for msg in sent)
    assert any("err 2" in msg for msg in sent)
    assert not any("line 1" in msg for msg in sent)
