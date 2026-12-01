"""Поиск Яндекс Станций в локальной сети через mDNS (только стандартная библиотека)."""
import socket, struct, time

MDNS_ADDR, MDNS_PORT = "224.0.0.251", 5353
SERVICE = "_yandexio._tcp.local"


def _query(name, qtype=12):
    q = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\x00"
    return struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0) + q + struct.pack(">HH", qtype, 1)


def _name(data, off):
    parts, jumped, end = [], False, off
    while True:
        ln = data[off]
        if ln == 0:
            off += 1
            break
        if ln & 0xC0 == 0xC0:
            ptr = ((ln & 0x3F) << 8) | data[off + 1]
            if not jumped:
                end = off + 2
            jumped, off = True, ptr
            continue
        parts.append(data[off + 1:off + 1 + ln].decode("utf-8", "replace"))
        off += 1 + ln
    return ".".join(parts), (end if jumped else off)


def parse(data):
    """Возвращает список записей (type, name, value)."""
    recs = []
    try:
        _, _, qd, an, ns, ar = struct.unpack(">HHHHHH", data[:12])
        off = 12
        for _ in range(qd):
            _, off = _name(data, off)
            off += 4
        for _ in range(an + ns + ar):
            nm, off = _name(data, off)
            t, _, _, rl = struct.unpack(">HHIH", data[off:off + 10])
            off += 10
            rd = data[off:off + rl]
            if t == 12:
                recs.append((12, nm, _name(data, off)[0]))
            elif t == 33:
                port = struct.unpack(">H", rd[4:6])[0]
                recs.append((33, nm, (port, _name(data, off + 6)[0])))
            elif t == 16:
                txt, i = {}, 0
                while i < len(rd):
                    n = rd[i]
                    kv = rd[i + 1:i + 1 + n].decode("utf-8", "replace")
                    i += 1 + n
                    if "=" in kv:
                        k, v = kv.split("=", 1)
                        txt[k] = v
                recs.append((16, nm, txt))
            elif t == 1 and rl == 4:
                recs.append((1, nm, socket.inet_ntoa(rd)))
            off += rl
    except Exception:
        pass
    return recs


def scan(timeout=4.0):
    """Ищет станции. Возвращает список dict: name, ip, port, id, platform."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("", MDNS_PORT))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                     struct.pack("4sl", socket.inet_aton(MDNS_ADDR), socket.INADDR_ANY))
    except OSError:
        s.close()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)  # порт занят - слушаем ответы напрямую
        s.bind(("", 0))
    s.settimeout(0.5)
    ptrs, srv, txts, addrs = set(), {}, {}, {}
    end, last_q = time.time() + timeout, 0
    while time.time() < end:
        if time.time() - last_q > 1.2:
            for q in (_query(SERVICE, 12),):
                s.sendto(q, (MDNS_ADDR, MDNS_PORT))
            last_q = time.time()
        try:
            data, src = s.recvfrom(9000)
        except socket.timeout:
            continue
        except OSError:
            break
        for t, nm, val in parse(data):
            if t == 12 and nm == SERVICE:
                ptrs.add(val)
            elif t == 33:
                srv[nm] = val
            elif t == 16:
                txts[nm] = val
            elif t == 1:
                addrs[nm] = val
        for inst in list(srv):  # у некоторых станций ответ приходит без адреса
            addrs.setdefault(srv[inst][1], src[0])
    s.close()
    out = []
    for inst in sorted(set(ptrs) | {n for n in srv if n.endswith(SERVICE)}):
        port, host = srv.get(inst, (0, ""))
        t = txts.get(inst, {})
        out.append({
            "name": inst.replace("." + SERVICE, ""),
            "ip": addrs.get(host, ""), "port": port,
            "id": t.get("deviceId", ""), "platform": t.get("platform", ""),
        })
    return out
