import select
import socket
import threading
import time


class Converter:
    """A transparent RS485 to Ethernet converter with these boards behind it."""

    def __init__(self, board, piece=100):
        self.board, self.piece = board, piece
        self.server = socket.create_server(("127.0.0.1", 0))
        self.server.settimeout(0.05)
        self.url = f"tcp://127.0.0.1:{self.server.getsockname()[1]}"
        self.received, self.connections, self.client = b"", 0, None
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.run)
        self.thread.start()

    def run(self):
        while not self.done.is_set():
            if self.client is None:
                try:
                    self.client = self.server.accept()[0]
                    self.connections += 1
                except TimeoutError:
                    continue
            try:
                if select.select([self.client], [], [], 0.005)[0]:
                    data = self.client.recv(4096)
                    if not data:
                        self.client = None
                        continue
                    self.received += data
                    self.board.write(data)
                out = self.board.read_available()
                for at in range(0, len(out), self.piece):
                    self.client.sendall(out[at : at + self.piece])
                    time.sleep(0.002)
            except OSError:
                self.client = None

    def cut(self):
        self.client.shutdown(socket.SHUT_RDWR)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.done.set()
        self.thread.join()
        self.server.close()
        if self.client:
            self.client.close()
