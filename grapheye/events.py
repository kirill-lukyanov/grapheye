"""SSE broadcasting of graph revisions."""

from __future__ import annotations

import asyncio
import json
import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .store import GraphStore

# How often the server compares the fingerprint while SSE subscribers exist.
# Needed for edits made outside the API (for example, G.add_edge() from the
# next notebook cell): networkx does not notify about changes, so they can
# only be detected by comparing revisions.
WATCH_INTERVAL = 3.0


class RevisionHub:
    """SSE subscribers and revision coalescing.

    A subscriber queue holds at most one entry: a slow client receives only
    the latest revision, not the whole history of changes.
    """

    def __init__(self, store: GraphStore, watch_interval: float = WATCH_INTERVAL) -> None:
        self._store = store
        self._subscribers: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[tuple[str, str] | None]]] = set()
        self._lock = threading.Lock()
        self._watch_interval = max(0.05, float(watch_interval))
        self._watch_task: asyncio.Task[None] | None = None
        # The revision that has already been broadcast (or seen at startup):
        # the watcher must not wake clients again for the same edit. The base
        # revision is taken when the first SSE client connects, so the
        # fingerprint is not computed unnecessarily when the app is created.
        self._last_revision: str | None = None

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    @staticmethod
    def _message(kind: str, data: str) -> str:
        return f"event: {kind}\ndata: {data}\n\n"

    @staticmethod
    def _offer(queue: asyncio.Queue[tuple[str, str] | None], item: tuple[str, str] | None) -> None:
        """Queue an SSE item: stale revisions coalesce, shakes never do.

        A slow client receives at most one pending revision plus one pending
        shake; `None` (shutdown) is always delivered.
        """
        if item is None:
            try:
                while True:
                    queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                queue.put_nowait(item)
            except asyncio.QueueFull:  # pragma: no cover — just drained
                pass
            return
        kind, _data = item
        if kind == "shake":
            try:
                queue.put_nowait(item)
            except asyncio.QueueFull:
                pass  # one pending shake is enough
            return
        # Revision: drop superseded revisions, keep a pending shake.
        pending: list[tuple[str, str] | None] = []
        try:
            while True:
                pending.append(queue.get_nowait())
        except asyncio.QueueEmpty:
            pass
        shake = next((p for p in pending if p is not None and p[0] == "shake"), None)
        if shake is not None:
            try:
                queue.put_nowait(shake)
            except asyncio.QueueFull:
                return
        try:
            queue.put_nowait(item)
        except asyncio.QueueFull:
            pass

    def broadcast(self, revision: str | None = None) -> None:
        """Broadcast a revision to all subscribers.

        revision can be passed from a ready payload to avoid computing the
        fingerprint a second time for the same mutation.
        """
        if revision is None:
            revision = self._store.fingerprint()
        with self._lock:
            self._last_revision = revision
            subscribers = list(self._subscribers)
        dead: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[tuple[str, str] | None]]] = []
        for loop, queue in subscribers:
            try:
                if loop.is_closed():
                    dead.append((loop, queue))
                    continue
                loop.call_soon_threadsafe(self._offer, queue, ("revision", revision))
            except Exception:  # noqa: BLE001 — the loop may have closed between checks
                dead.append((loop, queue))
        if dead:
            with self._lock:
                for item in dead:
                    self._subscribers.discard(item)

    def broadcast_shake(self) -> None:
        """Ask all subscribers to run the editor "Shake" (unpin + physics on).

        No graph change, no history entry, no revision broadcast — clients
        just reheat their local simulation. Does nothing without subscribers.
        """
        with self._lock:
            subscribers = list(self._subscribers)
        dead: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[tuple[str, str] | None]]] = []
        for loop, queue in subscribers:
            try:
                if loop.is_closed():
                    dead.append((loop, queue))
                    continue
                loop.call_soon_threadsafe(self._offer, queue, ("shake", ""))
            except Exception:  # noqa: BLE001 — the loop may have closed between checks
                dead.append((loop, queue))
        if dead:
            with self._lock:
                for item in dead:
                    self._subscribers.discard(item)

    def broadcast_if_changed(self) -> bool:
        """Broadcast a revision only if the graph has changed.

        Returns True if an event was sent. Used by the notebook hook: after a
        cell it compares the fingerprint and does not wake clients without a
        real edit. Does nothing when there are no subscribers.
        """
        with self._lock:
            if not self._subscribers:
                return False
        revision = self._store.fingerprint()
        with self._lock:
            if revision == self._last_revision:
                return False
        self.broadcast(revision)
        return True

    def _ensure_watcher(self) -> None:
        """Start the background revision comparison (called from the event loop)."""
        if self._watch_task is None or self._watch_task.done():
            self._watch_task = asyncio.create_task(self._watch())

    def _stop_watcher_if_idle(self) -> None:
        """Stop the comparison when no SSE subscribers remain."""
        with self._lock:
            idle = not self._subscribers
        if idle and self._watch_task is not None:
            self._watch_task.cancel()
            self._watch_task = None

    async def _watch(self) -> None:
        """Detect edits made outside the API (directly in the graph)."""
        while True:
            await asyncio.sleep(self._watch_interval)
            try:
                revision = await asyncio.to_thread(self._store.fingerprint)
            except Exception:  # noqa: BLE001 — the graph may be changing under us
                continue
            with self._lock:
                if self._last_revision is None:
                    self._last_revision = revision
                    continue
                if revision == self._last_revision:
                    continue
            self.broadcast(revision)

    def shutdown(self) -> None:
        """End all SSE streams so server shutdown does not wait for clients.

        uvicorn's graceful shutdown waits for open connections, and an SSE
        stream never ends on its own — without this, Ctrl+C hangs until every
        browser tab is closed. Queued `None` is the end-of-stream sentinel.
        """
        with self._lock:
            subscribers = list(self._subscribers)
            task = self._watch_task
            self._watch_task = None
        for loop, queue in subscribers:
            try:
                if not loop.is_closed():
                    loop.call_soon_threadsafe(self._offer, queue, None)
            except Exception:  # noqa: BLE001 — the loop may have closed between checks
                pass
        if task is not None:
            try:
                task.cancel()
            except Exception:  # noqa: BLE001 — already done / loop closed
                pass

    async def event_stream(self):
        queue: asyncio.Queue[tuple[str, str] | None] = asyncio.Queue(maxsize=4)
        loop = asyncio.get_running_loop()
        revision = self._store.fingerprint()
        with self._lock:
            if self._last_revision is None:
                self._last_revision = revision
            self._subscribers.add((loop, queue))
        self._ensure_watcher()
        try:
            yield self._message("revision", json.dumps({"revision": revision}))
            while True:
                try:
                    # 15 s heartbeat so proxies do not drop the connection
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                    if item is None:  # server shutdown — end the stream
                        break
                    kind, data = item
                    if kind == "revision":
                        yield self._message(kind, json.dumps({"revision": data}))
                    else:
                        yield self._message(kind, "{}")
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            with self._lock:
                self._subscribers.discard((loop, queue))
            self._stop_watcher_if_idle()
