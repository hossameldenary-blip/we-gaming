import marshal
import struct

from PyInstaller.archive.readers import CArchiveReader

EXE = r"D:\WE-Gaming-Setup\patch\WE-Gaming-original.exe"
MAGIC = b"MEI\014\013\012\013\016"
COOKIE = "!8sIIII64s"
ENTRY = "!IIIIBc"

blob = open(EXE, "rb").read()
cookie_start = blob.rfind(MAGIC)
magic, archive_length, toc_offset, toc_length, pyvers, pylib = struct.unpack(
    COOKIE, blob[cookie_start : cookie_start + struct.calcsize(COOKIE)]
)
archive_start = cookie_start + struct.calcsize(COOKIE) - archive_length
region = blob[archive_start + toc_offset : archive_start + toc_offset + toc_length]
pos = 0
while pos < len(region):
    elen, eoff, dlen, uncomp, flag, tcode = struct.unpack(ENTRY, region[pos : pos + struct.calcsize(ENTRY)])
    nlen = elen - struct.calcsize(ENTRY)
    name = region[pos + struct.calcsize(ENTRY) : pos + struct.calcsize(ENTRY) + nlen].rstrip(b"\0").decode()
    print(f"{name!r:44} typecode={tcode.decode()} compress={flag} offset={eoff} len={dlen} uncomp={uncomp}")
    if name == "main":
        raw = blob[archive_start + eoff : archive_start + eoff + dlen]
        import zlib

        payload = zlib.decompress(raw) if flag else raw
        co = marshal.loads(payload)
        print("   co_filename", repr(co.co_filename), "firstlineno", co.co_firstlineno, "flags", co.co_flags)
        for k in co.co_consts:
            if hasattr(k, "co_code") and k.co_name == "data_dir":
                print("   data_dir firstlineno", k.co_firstlineno, "filename", repr(k.co_filename))
    pos += elen
