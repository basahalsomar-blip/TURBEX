"""A Worker started without the caller keeping a reference must still deliver its result."""
import gc
import time

from PySide6.QtCore import QEventLoop, QThreadPool, QTimer
from PySide6.QtWidgets import QApplication

from ui.controller import Worker


def _app():
    return QApplication.instance() or QApplication([])


def _run(fn):
    app = _app()
    got = []
    loop = QEventLoop()

    def start():
        w = Worker(fn)
        w.s.done.connect(lambda r: (got.append(("done", r)), loop.quit()))
        w.s.failed.connect(lambda m: (got.append(("failed", m)), loop.quit()))
        QThreadPool.globalInstance().start(w)

    start()
    gc.collect()
    QTimer.singleShot(200, gc.collect)
    QTimer.singleShot(6000, loop.quit)
    loop.exec()
    app.processEvents()
    return got


def test_result_delivered_without_caller_reference():
    def slow():
        time.sleep(1.0)
        return 42
    assert _run(slow) == [("done", 42)]


def test_failure_delivered_and_worker_released():
    def boom():
        time.sleep(0.5)
        raise RuntimeError("x")
    got = _run(boom)
    assert got and got[0][0] == "failed"
    _app().processEvents()
    assert not Worker._live
