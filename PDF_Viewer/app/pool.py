"""Pool of render processes.

Pages are rendered in separate processes so the window never freezes, and
several CPU cores work at once on big drawings. Jobs wait in priority queues
in the main process; each view replaces its own queued jobs every time it
repaints, so only what is on screen right now gets rendered.
"""
import os
import itertools
import traceback
import multiprocessing as mp
from collections import OrderedDict

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from .worker import Engine, worker_main, fitz

PRIO_VISIBLE, PRIO_SEARCH, PRIO_BACKGROUND = 0, 1, 2
IN_FLIGHT_PER_WORKER = 2


class _Listener(QThread):
    message = Signal(object)

    def __init__(self, q):
        super().__init__()
        self.q = q

    def run(self):
        fitz._load() if hasattr(fitz, "_load") else None
        while True:
            try:
                msg = self.q.get()
            except (EOFError, OSError):
                break
            if msg is None:
                break
            self.message.emit(msg)


class RenderPool(QObject):
    def __init__(self, workers=None):
        super().__init__()
        self.clients = {}
        self._cids = itertools.count(1)
        self._jids = itertools.count(1)
        self.queues = [OrderedDict(), OrderedDict(), OrderedDict()]
        self.inflight = {}           # jid -> (gkey, worker)
        self.inflight_keys = set()
        self.workers = []
        self.listener = None
        self.outq = None
        self.local = Engine()
        self._local_timer = QTimer(self)
        self._local_timer.setSingleShot(True)
        self._local_timer.setInterval(0)
        self._local_timer.timeout.connect(self._run_local)
        self._want = workers or max(1, min(4, (os.cpu_count() or 2) - 1))
        self._started = False

    def ensure_started(self):
        """Spawn the worker processes if they are not up yet.

        Spawning at construction added over a second to every launch before
        the window appeared. Now the window shows first and calls this in the
        background; a submit that beats it starts the workers itself.
        """
        if self._started:
            return
        self._started = True
        n = self._want
        try:
            self._start(n)
        except Exception:
            traceback.print_exc()
            self.workers = []

    def _start(self, n):
        ctx = mp.get_context("spawn")
        self.outq = ctx.Queue()
        for i in range(n):
            inbox = ctx.Queue()
            proc = ctx.Process(target=worker_main, args=(i, inbox, self.outq),
                               daemon=True, name="mechpdf-render-%d" % i)
            proc.start()
            self.workers.append({"proc": proc, "inbox": inbox, "ready": False, "busy": 0})
        self.listener = _Listener(self.outq)
        self.listener.message.connect(self._on_message)
        self.listener.start()

    # ---- clients -----------------------------------------------------------
    def register(self, client):
        cid = next(self._cids)
        self.clients[cid] = client
        return cid

    def unregister(self, cid):
        self.clients.pop(cid, None)
        for q in self.queues:
            for k in [k for k in q if k[0] == cid]:
                del q[k]

    def register_doc(self, doc_id, doc):
        self.local.register(doc_id, doc)

    def close_doc(self, doc_id):
        self.local.close(doc_id)
        for w in self.workers:
            try:
                w["inbox"].put(("close", doc_id))
            except Exception:
                pass

    def request(self, cid, prio, jobs, replace=True):
        """jobs: list of (key, job_dict) in the order they should run."""
        self.ensure_started()
        q = self.queues[prio]
        if replace:
            for k in [k for k in q if k[0] == cid]:
                del q[k]
        for key, job in jobs:
            gk = (cid, key)
            if gk in self.inflight_keys or gk in q:
                continue
            q[gk] = job
        self._dispatch()

    # ---- dispatch ----------------------------------------------------------
    def _next_job(self):
        for q in self.queues:
            if q:
                return q.popitem(last=False)
        return None

    def _dispatch(self):
        ready = [w for w in self.workers if w["ready"]]
        if not ready:
            if any(self.queues):
                self._local_timer.start()
            return
        while True:
            w = min(ready, key=lambda x: x["busy"])
            if w["busy"] >= IN_FLIGHT_PER_WORKER:
                return
            nxt = self._next_job()
            if nxt is None:
                return
            gk, job = nxt
            jid = next(self._jids)
            self.inflight[jid] = (gk, w)
            self.inflight_keys.add(gk)
            w["busy"] += 1
            w["inbox"].put(("job", jid, job))

    def _run_local(self):
        """Used only until the first worker process reports ready."""
        if any(w["ready"] for w in self.workers):
            self._dispatch()
            return
        nxt = self._next_job()
        if nxt is None:
            return
        gk, job = nxt
        try:
            res, err = self.local.execute(job), None
        except Exception as e:
            res, err = None, str(e)
        self._deliver(gk, res, err)
        if any(self.queues):
            self._local_timer.start()

    def _on_message(self, msg):
        typ, wid, jid, payload = msg
        w = self.workers[wid]
        if typ == "ready":
            w["ready"] = True
            self._dispatch()
            return
        info = self.inflight.pop(jid, None)
        w["busy"] = max(0, w["busy"] - 1)
        if info is not None:
            gk = info[0]
            self.inflight_keys.discard(gk)
            if typ == "res":
                self._deliver(gk, payload, None)
            else:
                self._deliver(gk, None, payload)
        self._dispatch()

    def _deliver(self, gk, res, err):
        client = self.clients.get(gk[0])
        if client is None:
            return
        try:
            client.on_job_result(gk[1], res, err)
        except Exception:
            traceback.print_exc()

    def shutdown(self):
        self._local_timer.stop()
        for w in self.workers:
            try:
                w["inbox"].put(None)
            except Exception:
                pass
        if self.outq is not None:
            try:
                self.outq.put(None)
            except Exception:
                pass
        if self.listener is not None:
            self.listener.wait(1500)
        for w in self.workers:
            w["proc"].join(0.5)
            if w["proc"].is_alive():
                w["proc"].terminate()
        self.workers = []
