"""禮貌擷取器：四件必做事（節流、重試、快取、紀錄）都在這個類別裡。

- 節流：單執行緒；兩次請求間隔至少 delay + U(0, jitter) 秒。
- 重試：逾時、連線錯誤、429、5xx 以指數退避重試（最多 MAX_RETRIES 次），尊重 Retry-After；
        404 / 403 等用戶端錯誤不重試。
- 快取：呼叫端傳入 cache_path 與 parse 函式，快取只存「解析後、已去識別化」的欄位，
        不存 HTML 原文（不保存內文全文、不留帳號 ID）。
- 紀錄：每個請求寫一行到 logs/<run>.log；結束時把統計（請求數、重試、位元組、耗時）
        附加到 logs/runs.jsonl，作為 W06 成本估算的實測依據。
"""
from __future__ import annotations

import gzip
import json
import logging
import random
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from common import LOG_DIR, MAX_RETRIES, TIMEOUT, USER_AGENT


class FetchError(Exception):
    pass


class PoliteFetcher:
    def __init__(self, delay: float, jitter: float, run_name: str,
                 max_retries: int = MAX_RETRIES, timeout: int = TIMEOUT):
        self.delay = delay
        self.jitter = jitter
        self.max_retries = max_retries
        self.timeout = timeout
        self._last = 0.0
        self.stats = {"requests": 0, "cache_hits": 0, "retries": 0, "errors": 0,
                      "bytes": 0, "net_seconds": 0.0, "status": {}}
        self.started = time.time()
        self.run_name = run_name

        LOG_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.log_path = LOG_DIR / f"{run_name}_{stamp}.log"
        self.log = logging.getLogger(f"ptt.{run_name}.{stamp}")
        self.log.setLevel(logging.INFO)
        fh = logging.FileHandler(self.log_path, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s\t%(levelname)s\t%(message)s"))
        self.log.addHandler(fh)
        self.log.info("start\tdelay=%.2f\tjitter=%.2f\tretries=%d\tua=%s",
                      delay, jitter, max_retries, USER_AGENT)

    # ---------- 節流 ----------
    def _throttle(self) -> None:
        wait = self._last + self.delay + random.uniform(0, self.jitter) - time.time()
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()

    # ---------- 單次請求 + 重試 ----------
    def _get(self, url: str) -> tuple:
        """回傳 (status, text, final_url)。404 等不重試的狀態直接回傳。"""
        req = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "gzip",
            "Accept-Language": "zh-TW,zh;q=0.9",
        })
        for attempt in range(1, self.max_retries + 1):
            self._throttle()
            t0 = time.time()
            status, body, final_url, retry_after = None, b"", url, None
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    status = resp.status
                    final_url = resp.geturl()
                    body = resp.read()
                    if resp.headers.get("Content-Encoding") == "gzip":
                        body = gzip.decompress(body)
            except urllib.error.HTTPError as e:
                status = e.code
                retry_after = e.headers.get("Retry-After") if e.headers else None
                try:
                    body = e.read()
                except Exception:  # noqa: BLE001
                    body = b""
            except Exception as e:  # noqa: BLE001  逾時、連線中斷、DNS 等
                status = f"EXC:{type(e).__name__}"
            elapsed = time.time() - t0
            self.stats["requests"] += 1
            self.stats["net_seconds"] += elapsed
            self.stats["bytes"] += len(body)
            key = str(status)
            self.stats["status"][key] = self.stats["status"].get(key, 0) + 1
            self.log.info("GET\t%s\tstatus=%s\tbytes=%d\tms=%d\tattempt=%d",
                          url, status, len(body), elapsed * 1000, attempt)

            retryable = (not isinstance(status, int)) or status == 429 or status >= 500
            if not retryable:
                return status, body.decode("utf-8", errors="replace"), final_url
            if attempt == self.max_retries:
                break
            self.stats["retries"] += 1
            backoff = min(120.0, 2.0 ** attempt) + random.uniform(0, 1.0)
            if retry_after and str(retry_after).isdigit():
                backoff = max(backoff, float(retry_after))
            self.log.warning("RETRY\t%s\tstatus=%s\tsleep=%.1f", url, status, backoff)
            time.sleep(backoff)
        self.stats["errors"] += 1
        self.log.error("GIVEUP\t%s\tstatus=%s", url, status)
        raise FetchError(f"{url} 重試 {self.max_retries} 次仍失敗（最後狀態 {status}）")

    # ---------- 快取 ----------
    def fetch_parsed(self, url: str, cache_path: Optional[Path],
                     parse: Callable[[int, str, str], dict],
                     use_cache: bool = True, store: bool = True) -> dict:
        """先查快取；沒有才發請求，解析後只把 parse() 的結果寫入快取。"""
        if use_cache and cache_path is not None and cache_path.exists():
            self.stats["cache_hits"] += 1
            self.log.info("CACHE\t%s", url)
            return json.loads(cache_path.read_text(encoding="utf-8"))
        status, text, final_url = self._get(url)
        parsed = parse(status, text, final_url)
        parsed["_url"] = url
        parsed["_status"] = status
        parsed["_fetched_at"] = datetime.now().isoformat(timespec="seconds")
        if store and cache_path is not None and status == 200:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
        return parsed

    # ---------- 紀錄：結束統計 ----------
    def summary(self, extra: Optional[dict] = None) -> dict:
        wall = time.time() - self.started
        s = dict(self.stats)
        s.update({
            "run": self.run_name,
            "finished_at": datetime.now().isoformat(timespec="seconds"),
            "wall_seconds": round(wall, 1),
            "net_seconds": round(s["net_seconds"], 1),
            "avg_latency_ms": round(1000 * s["net_seconds"] / s["requests"], 1) if s["requests"] else None,
            "sec_per_request": round(wall / s["requests"], 2) if s["requests"] else None,
            "delay": self.delay, "jitter": self.jitter,
            "log_file": self.log_path.name,
        })
        if extra:
            s.update(extra)
        with open(LOG_DIR / "runs.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
        self.log.info("summary\t%s", json.dumps(s, ensure_ascii=False))
        return s
