"""How long the way to a server is when it does not answer a ping: the same as traceroute, without root.

Packets that may pass only 1, 2, 3 ... routers are sent at once, and each router that drops one says so. The farthest answer is timed."""
import select
import socket
import statistics
import struct
import time

HOPS, ROUNDS, WAIT = 30, 3, 1.0
IP_RECVERR = 11                      # linux/in.h; Python has no name for it


def _answers(ip, port):
    """{hop: (ms, address)} of one round."""
    socks, poll, out = {}, select.poll(), {}
    try:
        for hop in range(1, HOPS + 1):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK)
            socks[s.fileno()] = s, hop, time.perf_counter()
            s.setsockopt(socket.IPPROTO_IP, IP_RECVERR, 1)
            s.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, hop)
            poll.register(s, 0)                  # an error is always reported
            s.sendto(b"kali-glass", (ip, port + hop))
        end = time.perf_counter() + WAIT
        while len(out) < HOPS and (left := end - time.perf_counter()) > 0:
            for fd, _ in poll.poll(left * 1000):
                now, (s, hop, sent) = time.perf_counter(), socks[fd]
                poll.unregister(fd)
                try:
                    _, extra, _, _ = s.recvmsg(64, 512, socket.MSG_ERRQUEUE)
                except OSError:
                    continue
                for level, kind, raw in extra:          # struct sock_extended_err, then the address of who answered
                    if level == socket.IPPROTO_IP and kind == IP_RECVERR and len(raw) >= 24 and raw[4] == 2:
                        out[hop] = (now - sent) * 1000, socket.inet_ntoa(struct.unpack_from("4s", raw, 20)[0])
    finally:
        for s, *_ in socks.values():
            s.close()
    return out


def farthest(ip):
    """(ms, True when the server itself answered), or None when nobody on the way did."""
    times, who = {}, {}
    for n in range(ROUNDS):
        try:
            for hop, (ms, by) in _answers(ip, 33434 + n * HOPS).items():
                times.setdefault(hop, []).append(ms)
                who[hop] = by
        except OSError:
            break
    if not times:
        return None
    home = [h for h in sorted(times) if who[h] == ip]
    hop = home[0] if home else max(times)
    return round(statistics.median(times[hop])), bool(home)
