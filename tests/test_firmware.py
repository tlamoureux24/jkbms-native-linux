"""A firmware file, and its way to a board that receives it block by block."""

import random
import shutil
import struct
import subprocess
import time
import zlib

import pytest
from test_changes import alone, ask, writes

from jkbms_native import firmware as F
from jkbms_native import protocol as P
from jkbms_native.changes import Outcome
from jkbms_native.demo import DemoLink, DemoPack

pytestmark = pytest.mark.skipif(not shutil.which("openssl"), reason="openssl makes the test files")


def image(model="DEMO-16S200A", version="0.1", size=5000):
    data = bytearray(random.Random(1).randbytes(size))
    struct.pack_into("<II", data, 0, 0x20005000, 0x08002145)
    for at, text in ((0x200, version), (0x210, "Jan 5 2026"), (0x230, "10:00:00"), (0x250, model)):
        data[at : at + 16] = text.encode().ljust(16, b"\0")
    return bytes(data)


def pack(content, built_ms=0, hours=0):
    content += struct.pack("<qi", built_ms, hours)
    plain = struct.pack("<I", len(content)) + zlib.compress(content)
    return subprocess.run(["openssl", "enc", "-aes-256-cbc", "-K", F.KEY.hex(), "-iv", "0" * 32],
                          input=plain, capture_output=True, check=True).stdout


def test_reading_a_file():
    f = F.load(pack(image()))
    assert (f.model, f.version, f.built, f.expires) == ("DEMO-16S200A", "0.1", "Jan 5 2026 10:00:00", None)
    assert f.image == image() and f.blocks == 40


@pytest.mark.parametrize("data", [
    b"", b"abc", bytes(160), pack(image())[:-16], pack(image()[:300]), pack(bytes(5000)),
    pack(image(version="x")), pack(image(model="")),
])
def test_files_that_are_not_firmware(data):
    with pytest.raises(F.FirmwareError):
        F.load(data)


def test_what_jk_would_refuse():
    f = F.load(pack(image("A", "15.41")))
    assert F.objections(f, "A", "15.39") == [] and F.allowed(f, "A", "15.39", False)
    assert F.objections(f, "A", "15.41") == [("older", True)]
    assert F.allowed(f, "A", "15.41", True) and not F.allowed(f, "A", "15.41", False)
    for model, version in (("B", "15.39"), ("A", "19.02"), ("A", ""), ("", "")):
        assert not F.allowed(f, model, version, True)
    old = F.load(pack(image("A", "15.41"), built_ms=1_000, hours=1))
    assert F.objections(old, "A", "15.39") == [("expired", True)]


def test_blocks():
    first, last = F.block(bytes(200), 1), F.block(bytes(200), 2)
    assert first == bytes([1, 1, 254]) + bytes(128) + bytes([0])
    assert last[131:] == bytes([sum(last[3:131]) & 255, 4, 4, 4]) and last[3 + 72 : 131] == b"\xff" * 56
    assert F.block(bytes(128 * 300), 257)[1:3] == bytes([1, 254])


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    for name, value in (("LOADER_START", 0.5), ("BLOCK_TIMEOUT", 0.15), ("RESTART_TIMEOUT", 2.0)):
        monkeypatch.setattr(f"jkbms_native.monitor.{name}", value)


FILE = F.load(pack(image()))


def test_a_new_firmware_from_end_to_end():
    link, progress = alone(), []
    outcomes, batteries = ask(link, F.Flash(1, FILE), on_progress=lambda *a: progress.append(a), limit=20)
    assert outcomes == [Outcome.DONE] and batteries[1].info["firmware"] == "0.1"
    assert link.packs[1].received[:5000] == image() and set(link.packs[1].received[5000:]) == {0xFF}
    assert progress[0] == (0, 40) and progress[-1] == (40, 40)


@pytest.mark.parametrize("wrong", [image("OTHER"), image(version="1.0"), image(version="0.0")])
def test_nothing_is_sent_when_the_file_does_not_suit(wrong):
    link = alone()
    assert ask(link, F.Flash(1, F.load(pack(wrong))))[0] == [Outcome.INVALID] and not writes(link)


def test_never_with_two_boards():
    link = DemoLink()
    assert ask(link, F.Flash(1, FILE), ready=lambda: len(link.sent) > 60)[0] == [Outcome.NOT_SENT]
    assert not writes(link)


class Poor(DemoLink):
    """A line that loses or damages some of what crosses it during the update."""

    def __init__(self, lose=(), damage=(), mute=(), dead=0, cut=()):
        super().__init__([DemoPack(1, 280.0, 214.6, 31.0, seed=4)])
        self.lose, self.damage, self.mute, self.dead, self.cut = lose, damage, mute, dead, set(cut)
        self.count = 0

    def write(self, data):
        if len(data) < 132:
            return super().write(data)
        self.count += 1
        if self.count in self.cut:
            raise ConnectionError("cut")
        if self.count in self.lose or self.dead and self.count >= self.dead:
            return None
        if self.count in self.damage:
            data = data[:50] + bytes([data[50] ^ 1]) + data[51:]
        super().write(data)
        if self.count in self.mute:
            self._out.clear()
        return None


@pytest.mark.parametrize("line", [
    {"lose": (3, 4)}, {"damage": (1, 7, 8, 40)}, {"mute": (5,)}, {"mute": (40,)}, {"cut": (9, 20)},
])
def test_a_poor_line_is_overcome(line, monkeypatch):
    monkeypatch.setattr("jkbms_native.monitor.REOPEN_AFTER", 0.1)
    link = Poor(**line)
    outcomes, _ = ask(link, F.Flash(1, FILE), limit=30)
    assert outcomes == [Outcome.DONE] and link.packs[1].received[:5000] == image()


def test_a_board_that_stays_without_a_program_is_said_so():
    link = Poor(dead=10)
    assert ask(link, F.Flash(1, FILE), limit=30)[0] == [Outcome.BROKEN]


class Last(Poor):
    """The last block is damaged on its way; the end marks behind it may be too."""

    marks = True

    def write(self, data):
        if len(data) == 135 and not self.damage:
            self.damage = (self.count + 1,)
            data = data if self.marks else data[:132]
        return super().write(data)


def test_a_last_block_refused_is_never_a_success(monkeypatch):
    left = Last()  # the marks made the loader leave, one block short
    assert ask(left, F.Flash(1, FILE), limit=30)[0] == [Outcome.INCOMPLETE]
    assert len(left.packs[1].received) == 39 * F.BLOCK
    monkeypatch.setattr(Last, "marks", False)
    stayed = Last()  # it is sent again, and taken
    assert ask(stayed, F.Flash(1, FILE), limit=30)[0] == [Outcome.DONE]
    assert stayed.packs[1].received[:5000] == image()


def test_a_board_that_does_not_start_its_loader():
    class Deaf(DemoLink):
        def write(self, data):
            if data[1] == 0x10:
                self.sent.append(data)
            else:
                super().write(data)

    link = Deaf([DemoPack(1, 280.0, 214.6, 31.0, seed=4)])
    assert ask(link, F.Flash(1, FILE), limit=20)[0] == [Outcome.UNCHANGED]
    assert writes(link) == [P.command_request(1, "update", 0)]


def test_stopping_does_not_interrupt_an_update():
    link, stop = Poor(), []

    def progress(sent, total):
        if sent == 5 and not stop:
            stop.append(time.monotonic())
            monitors[0].stop()

    import jkbms_native.monitor as M
    monitors, init = [], M.Monitor.__init__

    def keep(self, *a, **k):
        monitors.append(self)
        init(self, *a, **k)

    M.Monitor.__init__ = keep
    try:
        outcomes, _ = ask(link, F.Flash(1, FILE), on_progress=progress, limit=20)
    finally:
        M.Monitor.__init__ = init
    assert stop and outcomes == [Outcome.DONE] and link.packs[1].received[:5000] == image()
