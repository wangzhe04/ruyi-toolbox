"""一张很小的 HEIC 照片，96×64：左上红，右下蓝，其余白。在 Windows 上用系统的编码器画出来的，不是谁拍的。"""
import base64
import struct

SMALL = base64.b85decode(
    '0000WW^{RQXk}?*00000ZE0pPXk}?*ZE0a<O=(C%0003!ZDn*}000000000XXk=`10000000000aA{+7000000000000000000004sdC7Z2$lO00031001LtX>Mi!000000RR916=`l}'
    'WdZ;I000310BCk&F#rGn03K;<Z({%e002Y)00962000010004{0002F0002NX>f9I0001^X>en20000KX>)L8000000001B0000$0001YXm(>m0Rcb&006K6000001MmR+{rLC+01E@4'
    '0096PKmiN^|Nj9%00093umAu90009311bVQp#T8@DnbDP0YCr%0|2l900RI30{{b{Fo6ZileaESz(YWR00093WB>pI0AvWF00968L;=8YfSVuy000nhX?SS>000032nYxO000(gaBX1#'
    '00000000310RsVo0{{R3KxT4fWdHyG0000000000000000000000000000000000000000000000000000000000000000000000!EIz=bN~PVwI~6v3&7-V*^m6<fB&d`m$tuiu<Hkj'
    '*opB|=i7FF_iU9r0M<TSxnk1m`^E#lyTk@my2gw3r+jG#6=39ai^|9tif&~^?R?pE3E`YDyN6PwXMqG~-0`~}Vkg~43_6KHJyv~{Z~fA+2pb|1=svI9dF?pCHL?nOJ-S&5geG&-a-ax7'
    'XBeUlXIvUCM}?7>VbF`DpWoqymq*im2GRX=YA_o3#EdP;GFNFexO1uGZ+r')


def turned(photo: bytes, kind: bytes, value: int) -> bytes:
    """给照片加一条「转多少」（irot）或「镜像」（imir），像手机横着拍时那样。后面空着的 free 让出地方，别的都不挪动。"""
    d = bytearray(photo)
    size = lambda at: struct.unpack(">I", d[at:at + 4])[0]  # noqa: E731

    def find(name, at, end):
        while d[at + 4:at + 8] != name:
            at += size(at)
            assert at < end, name
        return at
    meta, free = find(b"meta", 0, len(d)), find(b"free", 0, len(d))
    end = meta + size(meta)
    iprp, main = find(b"iprp", meta + 12, end), find(b"pitm", meta + 12, end) + 12
    ipco, ipma = find(b"ipco", iprp + 8, end), find(b"ipma", iprp + 8, end)
    count, at = 1, ipco + 8
    while at < ipco + size(ipco):
        count, at = count + 1, at + size(at)
    at = ipma + 16
    while d[at:at + 2] != d[main:main + 2]:
        at += 3 + d[at + 2]
    last = at + 3 + d[at + 2]
    d[at + 2] += 1
    d[last:last] = bytes([0x80 | count])
    d[ipco + size(ipco):ipco + size(ipco)] = struct.pack(">I4sB", 9, kind, value)
    for at, more in ((ipma + 9, 1), (ipco, 9), (iprp, 10), (meta, 10)):
        d[at:at + 4] = struct.pack(">I", size(at) + more)
    free += 10
    d[free:free + 4] = struct.pack(">I", size(free) - 10)
    del d[free + 8:free + 18]
    return bytes(d)
