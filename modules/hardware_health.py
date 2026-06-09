from __future__ import annotations

import json
import math
import os
import shutil
import statistics
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

import psutil

from modules.telegram_notifier import send_document, send_message


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        return float(v)
    except Exception:
        return float(default)


def _safe_int(v: Any, default: int = 0) -> int:
    try:
        return int(v)
    except Exception:
        return int(default)


def _resolve_env_value(value: Any) -> str:
    s = str(value or "").strip()
    if s.startswith("${") and s.endswith("}"):
        key = s[2:-1].strip()
        return str(os.environ.get(key, "")).strip()
    return s


def _percentile(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return float(values[0])
    xs = sorted(float(x) for x in values)
    k = (len(xs) - 1) * (float(p) / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return float(xs[int(k)])
    d0 = xs[f] * (c - k)
    d1 = xs[c] * (k - f)
    return float(d0 + d1)


class HardwareHealthMonitor:
    def __init__(self, config: Dict[str, Any] | None, logger=None):
        self.logger = logger
        self.config = config or {}
        settings = (self.config.get("settings") or {}) if isinstance(self.config, dict) else {}
        self.cfg = (settings.get("hardware_monitor") or {}) if isinstance(settings.get("hardware_monitor"), dict) else {}

        self.enabled = bool(self.cfg.get("enabled", False))
        self.sample_interval_sec = max(1.0, _safe_float(self.cfg.get("sample_interval_sec"), 2.0))
        self.include_process_stats = bool(self.cfg.get("include_process_stats", True))
        self.process_keywords = [str(x).lower() for x in (self.cfg.get("process_keywords") or ["ffmpeg", "python"]) if str(x).strip()]
        self.disk_paths = [str(x) for x in (self.cfg.get("disk_paths") or ["D:\\"]) if str(x).strip()]

        t = (self.cfg.get("thresholds") or {}) if isinstance(self.cfg.get("thresholds"), dict) else {}
        self.thresholds = {
            "cpu_pct": _safe_float(t.get("cpu_pct"), 92.0),
            "ram_pct": _safe_float(t.get("ram_pct"), 90.0),
            "gpu_util_pct": _safe_float(t.get("gpu_util_pct"), 95.0),
            "gpu_mem_pct": _safe_float(t.get("gpu_mem_pct"), 90.0),
            "disk_free_gb": _safe_float(t.get("disk_free_gb"), 10.0),
            "sustain_sec": _safe_float(t.get("sustain_sec"), 15.0),
            "alert_cooldown_sec": _safe_float(t.get("alert_cooldown_sec"), 600.0),
        }

        tg = (self.cfg.get("telegram") or {}) if isinstance(self.cfg.get("telegram"), dict) else {}
        self.tg_enabled = bool(tg.get("enabled", False))
        self.tg_token = _resolve_env_value(tg.get("bot_token", ""))
        self.tg_chat_id = _resolve_env_value(tg.get("chat_id", ""))
        self.tg_send_files = bool(tg.get("send_files", True))
        self.tg_send_on_start = bool(tg.get("send_on_start", False))
        self.tg_periodic_sec = max(0, _safe_int(tg.get("send_periodic_sec"), 0))

        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

        self.job_id = ""
        self.job_dir: Path | None = None
        self.stage = "INIT"
        self.started_at = 0.0
        self.ended_at = 0.0

        self.stats_path: Path | None = None
        self.summary_json_path: Path | None = None
        self.summary_csv_path: Path | None = None

        self.samples: List[Dict[str, Any]] = []
        self._breach_started_at: Dict[str, float] = {}
        self._last_alert_at: Dict[str, float] = {}
        self._last_periodic_sent = 0.0
        self._alert_events: List[Dict[str, Any]] = []

        self._has_nvidia_smi = shutil.which("nvidia-smi") is not None
        self._proc_cpu_warmup_done = False

    def _log(self, level: str, msg: str):
        try:
            if self.logger is None:
                return
            fn = getattr(self.logger, level, None)
            if callable(fn):
                fn(msg)
        except Exception:
            pass

    def set_stage(self, stage: str):
        try:
            with self._lock:
                self.stage = str(stage or "").strip() or self.stage
        except Exception:
            pass

    def start(self, job_id: str, job_run_dir: str | Path, metadata: Dict[str, Any] | None = None):
        if not self.enabled:
            return
        try:
            self.job_id = str(job_id)
            self.job_dir = Path(job_run_dir)
            self.job_dir.mkdir(parents=True, exist_ok=True)
            self.stats_path = self.job_dir / "hw_stats.jsonl"
            self.summary_json_path = self.job_dir / "hw_summary.json"
            self.summary_csv_path = self.job_dir / "hw_summary.csv"
            self.started_at = time.time()
            self.ended_at = 0.0
            self.samples = []
            self._breach_started_at = {}
            self._last_alert_at = {}
            self._last_periodic_sent = 0.0
            self._alert_events = []
            self.stage = "START"
            self._proc_cpu_warmup_done = False

            if self.stats_path.exists():
                self.stats_path.unlink(missing_ok=True)

            if metadata:
                meta_line = {
                    "ts_epoch": time.time(),
                    "job_id": self.job_id,
                    "stage": "META",
                    "meta": metadata,
                }
                self._append_jsonl(meta_line)

            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run_loop, name=f"hwmon-{self.job_id}", daemon=True)
            self._thread.start()

            if self.tg_enabled and self.tg_send_on_start:
                send_message(self.tg_token, self.tg_chat_id, f"[HW] Monitoring started for {self.job_id}")
        except Exception as e:
            self._log("warning", f"[HW_MON] start failed (fail-open): {e}")

    def stop(self, final_status: str = "DONE") -> Dict[str, Any]:
        if not self.enabled:
            return {}
        try:
            self._stop_event.set()
            if self._thread and self._thread.is_alive():
                self._thread.join(timeout=5.0)
            self.ended_at = time.time()
            summary = self._build_summary(final_status=final_status)
            self._write_summary(summary)
            self._send_final_report(summary)
            return summary
        except Exception as e:
            self._log("warning", f"[HW_MON] stop failed (fail-open): {e}")
            return {}

    def _append_jsonl(self, sample: Dict[str, Any]):
        try:
            if not self.stats_path:
                return
            with self.stats_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(sample, ensure_ascii=False) + "\n")
        except Exception as e:
            self._log("warning", f"[HW_MON] jsonl append failed: {e}")

    def _collect_disk(self) -> Dict[str, Dict[str, float]]:
        out: Dict[str, Dict[str, float]] = {}
        for p in self.disk_paths:
            try:
                usage = psutil.disk_usage(str(p))
                out[str(p)] = {
                    "free_gb": round(float(usage.free) / (1024 ** 3), 3),
                    "total_gb": round(float(usage.total) / (1024 ** 3), 3),
                    "percent": round(float(usage.percent), 2),
                }
            except Exception:
                out[str(p)] = {
                    "free_gb": -1.0,
                    "total_gb": -1.0,
                    "percent": -1.0,
                }
        return out

    def _collect_gpus(self) -> List[Dict[str, Any]]:
        if not self._has_nvidia_smi:
            return []
        cmd = [
            "nvidia-smi",
            "--query-gpu=index,name,utilization.gpu,utilization.memory,memory.used,memory.total,temperature.gpu,power.draw",
            "--format=csv,noheader,nounits",
        ]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
            if p.returncode != 0:
                return []
            rows = []
            for line in (p.stdout or "").splitlines():
                parts = [x.strip() for x in line.split(",")]
                if len(parts) < 8:
                    continue
                mem_used = _safe_float(parts[4], 0.0)
                mem_total = max(1.0, _safe_float(parts[5], 1.0))
                rows.append(
                    {
                        "index": _safe_int(parts[0], 0),
                        "name": parts[1],
                        "util_gpu_pct": _safe_float(parts[2], 0.0),
                        "util_mem_pct": _safe_float(parts[3], 0.0),
                        "mem_used_mb": mem_used,
                        "mem_total_mb": mem_total,
                        "mem_pct": round((mem_used / mem_total) * 100.0, 2),
                        "temperature_c": _safe_float(parts[6], 0.0),
                        "power_w": _safe_float(parts[7], 0.0),
                    }
                )
            return rows
        except Exception:
            return []

    def _collect_processes(self) -> Dict[str, List[Dict[str, Any]]]:
        if not self.include_process_stats:
            return {"top_cpu": [], "top_rss": []}
        try:
            if not self._proc_cpu_warmup_done:
                for pr in psutil.process_iter(["name"]):
                    try:
                        pr.cpu_percent(interval=None)
                    except Exception:
                        continue
                self._proc_cpu_warmup_done = True

            entries: List[Dict[str, Any]] = []
            for pr in psutil.process_iter(["pid", "name", "memory_info"]):
                try:
                    name = str((pr.info.get("name") or "")).lower()
                    if self.process_keywords and not any(k in name for k in self.process_keywords):
                        continue
                    cpu = float(pr.cpu_percent(interval=None))
                    rss_mb = float((pr.info.get("memory_info").rss if pr.info.get("memory_info") else 0) / (1024 ** 2))
                    entries.append(
                        {
                            "pid": int(pr.info.get("pid") or 0),
                            "name": str(pr.info.get("name") or ""),
                            "cpu_pct": round(cpu, 2),
                            "rss_mb": round(rss_mb, 2),
                        }
                    )
                except Exception:
                    continue

            top_cpu = sorted(entries, key=lambda x: x.get("cpu_pct", 0.0), reverse=True)[:5]
            top_rss = sorted(entries, key=lambda x: x.get("rss_mb", 0.0), reverse=True)[:5]
            return {"top_cpu": top_cpu, "top_rss": top_rss}
        except Exception:
            return {"top_cpu": [], "top_rss": []}

    def _collect_sample(self) -> Dict[str, Any]:
        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        cpu_pct = float(psutil.cpu_percent(interval=None))
        per_core = psutil.cpu_percent(interval=None, percpu=True)

        sample = {
            "ts_epoch": time.time(),
            "job_id": self.job_id,
            "stage": self.stage,
            "cpu_pct": round(cpu_pct, 2),
            "cpu_per_core_pct": [round(float(x), 2) for x in per_core],
            "ram_pct": round(float(vm.percent), 2),
            "ram_used_gb": round(float(vm.used) / (1024 ** 3), 3),
            "ram_total_gb": round(float(vm.total) / (1024 ** 3), 3),
            "swap_pct": round(float(sw.percent), 2),
            "disk": self._collect_disk(),
            "gpus": self._collect_gpus(),
            "processes": self._collect_processes() if self.include_process_stats else {"top_cpu": [], "top_rss": []},
        }
        return sample

    def _check_thresholds_and_alert(self, sample: Dict[str, Any]):
        now = float(sample.get("ts_epoch") or time.time())

        disk = sample.get("disk") or {}
        min_disk_free = 999999.0
        for p in self.disk_paths:
            free_gb = _safe_float(((disk.get(p) or {}).get("free_gb")), 999999.0)
            min_disk_free = min(min_disk_free, free_gb)

        gpus = sample.get("gpus") or []
        max_gpu_util = max([_safe_float(g.get("util_gpu_pct"), 0.0) for g in gpus], default=0.0)
        max_gpu_mem_pct = max([_safe_float(g.get("mem_pct"), 0.0) for g in gpus], default=0.0)

        checks = {
            "cpu_pct": _safe_float(sample.get("cpu_pct"), 0.0) >= self.thresholds["cpu_pct"],
            "ram_pct": _safe_float(sample.get("ram_pct"), 0.0) >= self.thresholds["ram_pct"],
            "gpu_util_pct": max_gpu_util >= self.thresholds["gpu_util_pct"],
            "gpu_mem_pct": max_gpu_mem_pct >= self.thresholds["gpu_mem_pct"],
            "disk_free_gb": min_disk_free <= self.thresholds["disk_free_gb"],
        }

        for metric, is_bad in checks.items():
            if is_bad:
                if metric not in self._breach_started_at:
                    self._breach_started_at[metric] = now
                sustain = now - self._breach_started_at[metric]
                if sustain >= self.thresholds["sustain_sec"]:
                    last = self._last_alert_at.get(metric, 0.0)
                    if (now - last) >= self.thresholds["alert_cooldown_sec"]:
                        self._last_alert_at[metric] = now
                        self._send_alert(metric, sample)
            else:
                self._breach_started_at.pop(metric, None)

    def _send_alert(self, metric: str, sample: Dict[str, Any]):
        self._alert_events.append(
            {
                "ts_epoch": float(sample.get("ts_epoch") or time.time()),
                "metric": str(metric),
                "stage": str(sample.get("stage") or ""),
            }
        )
        if not self.tg_enabled:
            return
        try:
            text = (
                f"[HW ALERT] {self.job_id}\n"
                f"metric={metric} stage={sample.get('stage')}\n"
                f"cpu={sample.get('cpu_pct')}% ram={sample.get('ram_pct')}%"
            )
            send_message(self.tg_token, self.tg_chat_id, text)
        except Exception as e:
            self._log("warning", f"[HW_MON] alert send failed (fail-open): {e}")

    def _send_periodic(self, sample: Dict[str, Any]):
        if not self.tg_enabled or self.tg_periodic_sec <= 0:
            return
        now = float(sample.get("ts_epoch") or time.time())
        if self._last_periodic_sent and (now - self._last_periodic_sent) < self.tg_periodic_sec:
            return
        self._last_periodic_sent = now
        text = (
            f"[HW] {self.job_id} stage={sample.get('stage')}\n"
            f"cpu={sample.get('cpu_pct')}% ram={sample.get('ram_pct')}%"
        )
        send_message(self.tg_token, self.tg_chat_id, text)

    def _run_loop(self):
        while not self._stop_event.is_set():
            try:
                sample = self._collect_sample()
                with self._lock:
                    self.samples.append(sample)
                self._append_jsonl(sample)
                self._check_thresholds_and_alert(sample)
                self._send_periodic(sample)
            except Exception as e:
                self._log("warning", f"[HW_MON] sample loop failed (fail-open): {e}")
            self._stop_event.wait(self.sample_interval_sec)

    def _build_summary(self, final_status: str) -> Dict[str, Any]:
        with self._lock:
            samples = list(self.samples)

        cpu_vals = [float(x.get("cpu_pct") or 0.0) for x in samples]
        ram_vals = [float(x.get("ram_pct") or 0.0) for x in samples]

        gpu_util_series: List[float] = []
        gpu_mem_used_series: List[float] = []
        gpu_mem_total_series: List[float] = []
        for s in samples:
            gpus = s.get("gpus") or []
            if gpus:
                gpu_util_series.append(max([_safe_float(g.get("util_gpu_pct"), 0.0) for g in gpus], default=0.0))
                gpu_mem_used_series.append(max([_safe_float(g.get("mem_used_mb"), 0.0) for g in gpus], default=0.0))
                gpu_mem_total_series.append(max([_safe_float(g.get("mem_total_mb"), 0.0) for g in gpus], default=0.0))
            else:
                gpu_util_series.append(0.0)
                gpu_mem_used_series.append(0.0)
                gpu_mem_total_series.append(0.0)

        peak_stage = "UNKNOWN"
        if samples:
            peak_sample = max(samples, key=lambda s: _safe_float(s.get("cpu_pct"), 0.0))
            peak_stage = str(peak_sample.get("stage") or "UNKNOWN")

        disk_min_free: Dict[str, float] = {}
        for p in self.disk_paths:
            vals = []
            for s in samples:
                vals.append(_safe_float(((s.get("disk") or {}).get(p) or {}).get("free_gb"), 0.0))
            disk_min_free[p] = min(vals) if vals else 0.0

        proc_peak_cpu: Dict[str, float] = {}
        proc_peak_rss: Dict[str, float] = {}
        if self.include_process_stats:
            for s in samples:
                procs = s.get("processes") or {}
                for p in (procs.get("top_cpu") or []):
                    key = f"{p.get('name')}#{p.get('pid')}"
                    proc_peak_cpu[key] = max(proc_peak_cpu.get(key, 0.0), _safe_float(p.get("cpu_pct"), 0.0))
                for p in (procs.get("top_rss") or []):
                    key = f"{p.get('name')}#{p.get('pid')}"
                    proc_peak_rss[key] = max(proc_peak_rss.get(key, 0.0), _safe_float(p.get("rss_mb"), 0.0))

        summary = {
            "job_id": self.job_id,
            "status": str(final_status or "UNKNOWN"),
            "started_at": self.started_at,
            "ended_at": self.ended_at if self.ended_at else time.time(),
            "duration_sec": round((self.ended_at if self.ended_at else time.time()) - self.started_at, 3),
            "samples_count": len(samples),
            "cpu_pct": {
                "avg": round(statistics.fmean(cpu_vals), 3) if cpu_vals else 0.0,
                "p95": round(_percentile(cpu_vals, 95), 3) if cpu_vals else 0.0,
                "max": round(max(cpu_vals), 3) if cpu_vals else 0.0,
            },
            "ram_pct": {
                "avg": round(statistics.fmean(ram_vals), 3) if ram_vals else 0.0,
                "p95": round(_percentile(ram_vals, 95), 3) if ram_vals else 0.0,
                "max": round(max(ram_vals), 3) if ram_vals else 0.0,
            },
            "gpu_util_pct": {
                "avg": round(statistics.fmean(gpu_util_series), 3) if gpu_util_series else 0.0,
                "p95": round(_percentile(gpu_util_series, 95), 3) if gpu_util_series else 0.0,
                "max": round(max(gpu_util_series), 3) if gpu_util_series else 0.0,
            },
            "gpu_mem_used_mb": {
                "avg": round(statistics.fmean(gpu_mem_used_series), 3) if gpu_mem_used_series else 0.0,
                "p95": round(_percentile(gpu_mem_used_series, 95), 3) if gpu_mem_used_series else 0.0,
                "max": round(max(gpu_mem_used_series), 3) if gpu_mem_used_series else 0.0,
            },
            "gpu_mem_total_mb": {
                "max": round(max(gpu_mem_total_series), 3) if gpu_mem_total_series else 0.0,
            },
            "disk_min_free_gb_by_path": {k: round(v, 3) for k, v in disk_min_free.items()},
            "peak_stage": peak_stage,
            "alerts_count": len(self._alert_events),
            "process_peaks": {
                "cpu_pct": dict(sorted(proc_peak_cpu.items(), key=lambda x: x[1], reverse=True)[:10]),
                "rss_mb": dict(sorted(proc_peak_rss.items(), key=lambda x: x[1], reverse=True)[:10]),
            },
        }
        return summary

    def _write_summary(self, summary: Dict[str, Any]):
        try:
            if self.summary_json_path:
                self.summary_json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
            if self.summary_csv_path:
                lines = ["metric,avg,p95,max"]
                for key in ("cpu_pct", "ram_pct", "gpu_util_pct", "gpu_mem_used_mb"):
                    row = summary.get(key) or {}
                    lines.append(f"{key},{row.get('avg', 0)},{row.get('p95', 0)},{row.get('max', 0)}")
                for path_key, free_gb in (summary.get("disk_min_free_gb_by_path") or {}).items():
                    lines.append(f"disk_min_free_gb[{path_key}],{free_gb},,")
                self.summary_csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except Exception as e:
            self._log("warning", f"[HW_MON] write summary failed: {e}")

    def _send_final_report(self, summary: Dict[str, Any]):
        if not self.tg_enabled:
            return
        try:
            text = format_hw_report_friendly(summary)
            send_message(self.tg_token, self.tg_chat_id, text)
            if self.tg_send_files:
                if self.summary_json_path and self.summary_json_path.exists():
                    send_document(self.tg_token, self.tg_chat_id, self.summary_json_path, caption=f"HW summary {self.job_id}")
                if self.summary_csv_path and self.summary_csv_path.exists():
                    send_document(self.tg_token, self.tg_chat_id, self.summary_csv_path, caption=f"HW summary csv {self.job_id}")
        except Exception as e:
            self._log("warning", f"[HW_MON] final telegram send failed (fail-open): {e}")


def format_hw_report(summary: Dict[str, Any]) -> str:
    """Build Telegram-friendly hardware report text.

    Rules:
    - if samples < 20, show avg/max for CPU/RAM/GPU util (omit p95)
    - include optional lines only if data is present
    """
    s = summary or {}
    samples = _safe_int(s.get("samples_count"), 0)
    show_p95 = samples >= 20

    def _fmt_triplet(metric_key: str, decimals: int = 2) -> str:
        d = (s.get(metric_key) or {}) if isinstance(s.get(metric_key), dict) else {}
        avg = _safe_float(d.get("avg"), 0.0)
        p95 = _safe_float(d.get("p95"), 0.0)
        mx = _safe_float(d.get("max"), 0.0)
        if show_p95:
            return f"{avg:.{decimals}f}/{p95:.{decimals}f}/{mx:.{decimals}f}"
        return f"{avg:.{decimals}f}/{mx:.{decimals}f}"

    lines = [
        f"HW REPORT | {s.get('job_id')} | {s.get('status')}",
        f"Duration: {_safe_float(s.get('duration_sec'), 0.0):.2f}s | Samples: {samples}",
    ]

    peak_stage = str(s.get("peak_stage") or "").strip()
    if peak_stage and peak_stage.upper() != "UNKNOWN":
        lines.append(f"Stage (peak): {peak_stage}")

    if show_p95:
        lines.append(f"CPU % (avg/p95/max): {_fmt_triplet('cpu_pct', 2)}")
        lines.append(f"RAM % (avg/p95/max): {_fmt_triplet('ram_pct', 2)}")
        lines.append(f"GPU util % (avg/p95/max): {_fmt_triplet('gpu_util_pct', 1)}")
    else:
        lines.append(f"CPU % (avg/max): {_fmt_triplet('cpu_pct', 2)}")
        lines.append(f"RAM % (avg/max): {_fmt_triplet('ram_pct', 2)}")
        lines.append(f"GPU util % (avg/max): {_fmt_triplet('gpu_util_pct', 1)}")

    gpu_used_max = _safe_float(((s.get("gpu_mem_used_mb") or {}).get("max")), 0.0)
    gpu_total_max = _safe_float(((s.get("gpu_mem_total_mb") or {}).get("max")), 0.0)
    if gpu_used_max > 0 or gpu_total_max > 0:
        if gpu_total_max > 0:
            lines.append(f"GPU mem (max): {gpu_used_max:.0f}MB / {gpu_total_max:.0f}MB")
        else:
            lines.append(f"GPU mem (max): {gpu_used_max:.0f}MB")

    disk_min = s.get("disk_min_free_gb_by_path") or {}
    if isinstance(disk_min, dict) and disk_min:
        disk_parts = [f"{k}:{_safe_float(v, 0.0):.1f}GB" for k, v in disk_min.items()]
        lines.append(f"Disk min free: {' | '.join(disk_parts)}")

    alerts_count = _safe_int(s.get("alerts_count"), 0)
    if alerts_count > 0:
        lines.append(f"Alerts: {alerts_count}")

    return "\n".join(lines)


def format_hw_report_friendly(summary: Dict[str, Any]) -> str:
    """Format user-friendly Telegram hardware report (Indonesian, newbie-friendly)."""
    s = summary or {}

    def _metric_triplet(prefix: str):
        # Supports both flat keys (cpu_avg) and nested dict (cpu_pct.avg)
        nested = s.get(prefix) if isinstance(s.get(prefix), dict) else {}
        avg = _safe_float(s.get(f"{prefix}_avg"), _safe_float(nested.get("avg"), 0.0))
        p95 = _safe_float(s.get(f"{prefix}_p95"), _safe_float(nested.get("p95"), 0.0))
        mx = _safe_float(s.get(f"{prefix}_max"), _safe_float(nested.get("max"), 0.0))
        return avg, p95, mx

    job_id = str(s.get("job_id") or "-")
    status = str(s.get("status") or "UNKNOWN")
    duration = _safe_float(s.get("duration_sec"), 0.0)
    samples = _safe_int(s.get("samples"), _safe_int(s.get("samples_count"), 0))
    peak_stage = str(s.get("peak_stage") or "UNKNOWN")
    alerts_count = _safe_int(s.get("alerts_count"), 0)
    show_p95 = samples >= 20

    cpu_avg, cpu_p95, cpu_max = _metric_triplet("cpu")
    if cpu_avg == 0 and cpu_max == 0:
        cpu_avg, cpu_p95, cpu_max = _metric_triplet("cpu_pct")
    ram_avg, ram_p95, ram_max = _metric_triplet("ram")
    if ram_avg == 0 and ram_max == 0:
        ram_avg, ram_p95, ram_max = _metric_triplet("ram_pct")
    gpu_avg, gpu_p95, gpu_max = _metric_triplet("gpu_util")
    if gpu_avg == 0 and gpu_max == 0:
        gpu_avg, gpu_p95, gpu_max = _metric_triplet("gpu_util_pct")

    gpu_mem_used_obj = s.get("gpu_mem_used_mb") if isinstance(s.get("gpu_mem_used_mb"), dict) else {}
    gpu_mem_total_obj = s.get("gpu_mem_total_mb") if isinstance(s.get("gpu_mem_total_mb"), dict) else {}
    gpu_mem_used_max = _safe_float(
        s.get("gpu_mem_used_mb_max"),
        _safe_float(gpu_mem_used_obj.get("max"), 0.0),
    )
    gpu_mem_total = _safe_float(
        s.get("gpu_mem_total_mb"),
        _safe_float(gpu_mem_total_obj.get("max"), 0.0),
    )

    disk_map = s.get("disk_min_free_gb_by_path") or {}
    if not isinstance(disk_map, dict):
        disk_map = {}

    def _status(mark: str, label: str) -> str:
        return f"{mark} {label}"

    # CPU rating
    # Avoid false-red on brief intro/render spikes: prioritize sustained load (p95) over max spike.
    if (cpu_p95 >= 92 and alerts_count > 0) or (cpu_max >= 98 and alerts_count >= 3):
        cpu_status = _status("❌", "Bahaya")
        cpu_level = "danger"
    elif (cpu_max >= 95) or (cpu_p95 >= 85):
        cpu_status = _status("⚠️", "Waspada")
        cpu_level = "warn"
    else:
        cpu_status = _status("✅", "OK")
        cpu_level = "ok"

    # RAM rating
    if ram_max > 90:
        ram_status = _status("❌", "Bahaya")
        ram_level = "danger"
    elif 80 <= ram_max <= 90:
        ram_status = _status("⚠️", "Waspada")
        ram_level = "warn"
    else:
        ram_status = _status("✅", "OK")
        ram_level = "ok"

    # GPU util rating (only if GPU exists)
    has_gpu = (gpu_mem_total > 0) or (gpu_max > 0) or (gpu_avg > 0)
    gpu_level = "ok"
    gpu_status = _status("✅", "OK")
    if has_gpu:
        if gpu_max > 97 and alerts_count > 0:
            gpu_status = _status("❌", "Bahaya")
            gpu_level = "danger"
        elif 90 <= gpu_max <= 97:
            gpu_status = _status("⚠️", "Waspada")
            gpu_level = "warn"

    # VRAM rating
    vram_level = "ok"
    vram_status = _status("✅", "OK")
    vram_ratio = 0.0
    if gpu_mem_total > 0:
        vram_ratio = (gpu_mem_used_max / gpu_mem_total) * 100.0
        if vram_ratio > 90:
            vram_status = _status("❌", "Bahaya")
            vram_level = "danger"
        elif 80 <= vram_ratio <= 90:
            vram_status = _status("⚠️", "Waspada")
            vram_level = "warn"

    # Disk rating from worst path
    disk_items = sorted(disk_map.items(), key=lambda kv: _safe_float(kv[1], 999999.0))
    worst_two = disk_items[:2]
    disk_min = _safe_float(worst_two[0][1], 999999.0) if worst_two else 999999.0
    if disk_min < 10:
        disk_status = _status("❌", "Bahaya")
        disk_level = "danger"
    elif 10 <= disk_min < 30:
        disk_status = _status("⚠️", "Waspada")
        disk_level = "warn"
    else:
        disk_status = _status("✅", "OK")
        disk_level = "ok"

    # Conclusion
    levels = [cpu_level, ram_level, disk_level]
    if has_gpu:
        levels.extend([gpu_level, vram_level])
    if "danger" in levels:
        conclusion = "❌ BAHAYA: beban sistem tinggi, bisa memicu gagal render/transcribe."
    elif "warn" in levels:
        conclusion = "⚠️ WASPADA: sistem mulai berat, masih jalan tapi perlu dipantau."
    else:
        conclusion = "✅ AMAN: resource normal, proses umumnya stabil."

    # Quick suggestion (priority-based)
    if cpu_level == "danger":
        quick = "Kurangi parallel render, turunkan preset, dan pakai NVENC kalau tersedia."
    elif ram_level == "danger":
        quick = "Kurangi parallel job, kecilkan batch, dan tutup aplikasi berat lain."
    elif disk_level == "danger":
        quick = "Bersihkan cache/temp atau pindahkan output ke drive yang lebih lega."
    elif vram_level == "danger":
        quick = "Turunkan model ASR/batch GPU dan tutup aplikasi lain yang pakai GPU."
    elif "warn" in levels:
        quick = "Pantau job berikutnya; jika sering naik, kurangi paralelisme sedikit."
    else:
        quick = "Lanjutkan setting saat ini, tidak ada tindakan khusus yang mendesak."

    def _fmt_load(avg: float, p95: float, mx: float, decimals: int = 1) -> str:
        if show_p95:
            return f"{avg:.{decimals}f}/{p95:.{decimals}f}/{mx:.{decimals}f}"
        return f"{avg:.{decimals}f}/{mx:.{decimals}f}"

    lines = [
        f"HW REPORT (Friendly) | {job_id} | {status}",
        f"⏱️ Durasi: {duration:.2f}s | Sampel: {samples} | Puncak: {peak_stage}",
        f"🧠 CPU: {_fmt_load(cpu_avg, cpu_p95, cpu_max, 1)}% {cpu_status}",
        f"🧺 RAM: {_fmt_load(ram_avg, ram_p95, ram_max, 1)}% {ram_status}",
    ]

    if has_gpu:
        gpu_line = f"🎮 GPU: {_fmt_load(gpu_avg, gpu_p95, gpu_max, 1)}% {gpu_status}"
        if gpu_mem_total > 0:
            gpu_line += f" | VRAM: {gpu_mem_used_max:.0f}/{gpu_mem_total:.0f}MB {vram_status}"
        lines.append(gpu_line)

    if worst_two:
        disk_text = " | ".join([f"{k}:{_safe_float(v, 0.0):.1f}GB" for k, v in worst_two])
        lines.append(f"💾 Disk: {disk_text} {disk_status}")

    lines.append(f"📌 Kesimpulan: {conclusion}")
    lines.append(f"✅ Saran cepat: {quick}")
    lines.append(f"🔔 Alerts: {alerts_count}")

    # Keep Telegram message compact (~15 lines target)
    return "\n".join(lines[:15])
