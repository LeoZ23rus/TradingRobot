"""Independent, bounded refreshes. A saved event may veto but never proves connectivity."""

from __future__ import annotations

import time
from datetime import datetime

from . import news, transport
from .news_monitor import observe, reconcile_halts

NORMAL = 90
RETRY = (10, 20, 40, 90)


def sample(item):
    started = time.time()
    backoff = {}
    try:
        with transport.capture() as attempts:
            name, rows, error = news.fetch(item, backoff=backoff)
    except Exception as exc:  # noqa: BLE001
        name, rows, error = item[0], [], type(exc).__name__
    finished = time.time()
    if any(dt.timestamp() > finished for _, _, dt, _ in rows):
        # Do not let a future-dated response become healthy on another feed's retry.
        rows = [row for row in rows if row[2].timestamp() <= finished]
        error = "Future news"
    return (name, rows, error), started, finished, backoff.get("seconds", 0), attempts


class NewsStream:
    """One outstanding request per source, one writer for the news journals.

    The account loop calls schedule only between completed collect jobs. Download
    workers never touch the feed, account state, or SQLite.
    """

    def __init__(self, c):
        self.urls = news.endpoints(c)
        self.required = self.urls.keys() - news.MEDIA.keys()
        self.ttl = c["news_ttl_seconds"]
        self.jobs = {}
        self.due = {}
        self.results = {}
        self.failures = {}
        self.last_ok = {}

    def schedule(self, pool, now, wait=False):
        for name, url in self.urls.items():
            if name not in self.jobs and now >= self.due.get(name, 0):
                self.jobs[name] = pool.submit(sample, (name, url))
        ready = [name for name, future in self.jobs.items() if wait or future.done()]
        return {name: self.jobs.pop(name) for name in ready}

    def collect(self, batch, previous, now=None):
        for name, job in batch.items():
            self.results[name] = job.result()
        now = time.time() if now is None else now
        answers = []
        expiry = {}
        for name in self.urls:
            if name not in self.results:
                answers.append((name, [], "WAITING"))
                continue
            (_, rows, err), start, end, *_ = self.results[name]
            if not start <= end <= now or now - start > self.ttl:
                err = err or "STALE_CHECK"
            if rows:
                newest = max(row[2].timestamp() for row in rows)
                expiry[name] = min(
                    start + self.ttl, newest + 3600 * news.MAX_AGE.get(name, 36)
                )
            answers.append((name, rows, err))
        feed = news.combine(answers, previous, datetime.fromtimestamp(now, news.MSK))
        feed["version"] = 140
        for name, health in feed["health"].items():
            if name not in self.results:
                continue
            _, start, end, minimum, *trace = self.results[name]
            if name in batch:
                failed = bool(health["error"])
                n = self.failures.get(name, 0) + 1 if failed else 0
                self.failures[name] = n
                if not failed:
                    self.last_ok[name] = end
                delay = NORMAL
                if failed and (name in self.required or "MEDIA" in feed["errors"]):
                    delay = RETRY[min(n, len(RETRY)) - 1]
                self.due[name] = end + max(delay, minimum)
            health.update(
                attempts=trace[0] if trace else [],
                checked_at=start,
                finished_at=end,
                last_ok=self.last_ok.get(name),
                failures=self.failures[name],
                next_check=self.due[name],
            )
        # Never re-date untouched feeds when e.g. only ISS is retried. Require
        # every mandatory feed and at least one independent outlet within TTL.
        media = [
            expiry[k]
            for k in news.MEDIA
            if k in expiry and not feed["health"][k]["error"]
        ]
        feed["valid_until"] = min(
            max(media, default=0), *(expiry.get(k, 0) for k in self.required)
        )
        return feed

    def record(self, batch, previous, folder, c):
        feed = self.collect(batch, previous)
        reconcile_halts(folder, feed)
        observe(folder, feed, c)
        return feed
