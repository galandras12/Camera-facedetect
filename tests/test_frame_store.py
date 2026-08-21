"""A megosztott képkocka tároló tesztjei."""

from __future__ import annotations

import threading
import time

from capture.camera import Frame
from capture.frame_store import FrameStore


def make_frame(camera: str, index: int) -> Frame:
    return Frame(camera_name=camera, image=[[index]], timestamp=time.time(), index=index)


def test_get_returns_none_before_first_frame():
    store = FrameStore()
    store.register("a")

    assert store.get("a") is None
    assert store.names == ["a"]


def test_publish_and_get():
    store = FrameStore()
    store.publish(make_frame("a", 1))

    assert store.get("a").index == 1


def test_only_the_latest_frame_is_kept():
    """A tároló nem sor: a régi képkocka értéktelen egy élő nézetben."""
    store = FrameStore()
    for index in range(1, 6):
        store.publish(make_frame("a", index))

    assert store.get("a").index == 5
    assert len(store) == 1


def test_cameras_do_not_interfere():
    store = FrameStore()
    store.publish(make_frame("a", 1))
    store.publish(make_frame("b", 7))

    assert store.get("a").index == 1
    assert store.get("b").index == 7
    assert set(store.snapshot()) == {"a", "b"}


def test_snapshot_is_a_copy():
    store = FrameStore()
    store.publish(make_frame("a", 1))
    snapshot = store.snapshot()
    store.publish(make_frame("b", 2))

    assert set(snapshot) == {"a"}


def test_wait_for_frame_returns_the_next_frame():
    store = FrameStore()
    store.register("a")

    def publish_soon():
        time.sleep(0.2)
        store.publish(make_frame("a", 42))

    threading.Thread(target=publish_soon, daemon=True).start()
    frame = store.wait_for_frame("a", timeout=5)

    assert frame is not None
    assert frame.index == 42


def test_wait_for_frame_times_out():
    store = FrameStore()
    store.register("a")

    assert store.wait_for_frame("a", timeout=0.2) is None


def test_notify_wakes_waiters_without_a_frame():
    """Leállításkor a várakozókat el kell engedni, kép nélkül is."""
    store = FrameStore()
    store.register("a")

    threading.Timer(0.1, lambda: store.notify("a")).start()
    started = time.time()
    frame = store.wait_for_frame("a", timeout=5)

    assert frame is None
    assert time.time() - started < 2


def test_clear_removes_the_frame():
    store = FrameStore()
    store.publish(make_frame("a", 1))
    store.clear("a")

    assert store.get("a") is None


def test_concurrent_writers_are_safe():
    """Több kameraszál egyszerre ír: nem veszhet el és nem keveredhet adat."""
    store = FrameStore()
    cameras = [f"cam{i}" for i in range(8)]

    def writer(name: str) -> None:
        for index in range(1, 51):
            store.publish(make_frame(name, index))

    threads = [threading.Thread(target=writer, args=(name,)) for name in cameras]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    snapshot = store.snapshot()
    assert set(snapshot) == set(cameras)
    assert all(frame.index == 50 for frame in snapshot.values())
