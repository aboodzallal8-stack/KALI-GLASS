"""Ping to many servers at once, and how long the way to a server is when it does not answer: the same as traceroute, without root.

Packets that may pass only 1, 2, 3 ... routers are sent at once, and each router that drops one says so. The farthest answer is timed."""
import select
import socket
import statistics
import struct
import time

HOPS, ROUNDS, WAIT = 30, 3, 1.0
IP_RECVERR = 11                      # linux/in.h; Python has no name for it


def burst(ips, count=12, gap=.05):
    """{ip: (median ms, how much it jumps, packets lost of ten)} of those that answered, all measured side by side in about a second.
    None when the system allows no ping without root."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK, socket.IPPROTO_ICMP)
    except OSError:
        return None
    ips, sent, took = list(dict.fromkeys(ips))[:100], {}, {}
    with s:
        begun = time.perf_counter()
        todo = [(begun + n * gap + i * gap / len(ips), n * len(ips) + i, ip) for n in range(count) for i, ip in enumerate(ips)]          # spread out, so they do not queue behind each other
        end = (todo[-1][0] if todo else begun) + WAIT
        while (now := time.perf_counter()) < end and sum(map(len, took.values())) < count * len(ips):
            while todo and todo[0][0] <= now:
                _, seq, ip = todo.pop(0)
                sent[seq] = ip, time.perf_counter()
                try:
                    s.sendto(struct.pack("!BBHHH", 8, 0, 0, 0, seq) + b"kali-glass", (ip, 0))
                except OSError:
                    pass
            if not select.select([s], [], [], max(0, min((todo[0][0] if todo else end) - time.perf_counter(), .2)))[0]:
                continue
            try:
                data, (by, _) = s.recvfrom(128)
            except OSError:
                continue
            at = time.perf_counter()
            seq = struct.unpack("!H", data[6:8])[0] if len(data) >= 8 and data[0] == 0 else -1
            if sent.get(seq, ("",))[0] == by:
                took.setdefault(by, []).append((at - sent.pop(seq)[1]) * 1000)
    return {ip: (round(statistics.median(t)), round(statistics.mean(abs(a - b) for a, b in zip(t, t[1:]))) if len(t) > 1 else 0, round(10 * (count - len(t)) / count)) for ip, t in took.items()}


def knock(host, port=443, count=5):
    """The same three numbers from opening a connection, for a machine that answers on the web but not to ping. None when it does neither.
    shortcut: a network that opens every connection itself looks too near here, compare with the distance if that is ever reported."""
    try:
        where, took = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0][4], []
    except OSError:
        return None
    for n in range(count):
        begun = time.perf_counter()
        try:
            socket.create_connection(where, WAIT).close()
            took.append((time.perf_counter() - begun) * 1000)
        except OSError:
            if n and not took:
                return None
    return (round(statistics.median(took)), round(statistics.mean(abs(a - b) for a, b in zip(took, took[1:]))) if len(took) > 1 else 0, round(10 * (count - len(took)) / count)) if took else None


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
