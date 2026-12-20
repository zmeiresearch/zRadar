"""Etherbone transport (register access over UDP port 1234), same interface as UartBone: read(addr, n) / write(addr, words).

Wraps LiteX's CommUDP (timeouts and probe included). Note: CommUDP binds its local socket to the same port number (1234)."""


class Etherbone:
    def __init__(self, ip="192.168.1.50", port=1234, timeout=1.0, comm_cls=None):
        if comm_cls is None:
            from litex.tools.remote.comm_udp import CommUDP as comm_cls
        self.comm = comm_cls(server=ip, port=port, timeout=timeout)
        self.comm.open()

    def read(self, addr, length=1):
        v = self.comm.read(addr, length)
        return v if isinstance(v, list) else [v]

    def write(self, addr, words):
        self.comm.write(addr, list(words))

    def close(self):
        self.comm.close()
