import struct, marshal, zlib, os, sys

def read_exe(path):
    with open(path, "rb") as fp:
        blob = fp.read()
    MAGIC = b"MEI\x0c\x0b\n\x0b\x0e"
    COOKIE_FORMAT = "!8sIIII64s"
    COOKIE_LENGTH = struct.calcsize(COOKIE_FORMAT)
    cookie_start = blob.rfind(MAGIC)
    magic, archive_length, toc_offset, toc_length, pyvers, pylib = struct.unpack(
        COOKIE_FORMAT, blob[cookie_start:cookie_start+COOKIE_LENGTH])
    archive_start = cookie_start + COOKIE_LENGTH - archive_length
    toc_region = blob[archive_start+toc_offset:archive_start+toc_offset+toc_length]
    TOC_ENTRY_FORMAT = "!IIIIBc"
    TOC_ENTRY_LENGTH = struct.calcsize(TOC_ENTRY_FORMAT)
    entries = []
    pos = 0
    while pos < len(toc_region):
        entry_length, entry_offset, data_length, uncompressed, flag, typecode = struct.unpack(
            TOC_ENTRY_FORMAT, toc_region[pos:pos+TOC_ENTRY_LENGTH])
        name_length = entry_length - TOC_ENTRY_LENGTH
        name = struct.unpack(f"{name_length}s", toc_region[pos+TOC_ENTRY_LENGTH:pos+TOC_ENTRY_LENGTH+name_length])[0]
        name = name.rstrip(b"\0").decode("utf-8")
        entries.append((name, entry_offset, data_length, uncompressed, flag, typecode))
        pos += entry_length
    return blob, archive_start, entries

blob, archive_start, entries = read_exe(r"D:\WeGaming 4\WE-Gaming\WE-Gaming-2.6.8.exe")
pyz_entry = next(e for e in entries if e[0]=="PYZ.pyz")
pyz_bytes = blob[archive_start+pyz_entry[1]:archive_start+pyz_entry[1]+pyz_entry[2]]
assert pyz_bytes[:4]==b"PYZ\0"
toc_pos = struct.unpack("!i", pyz_bytes[8:12])[0]
toc = marshal.loads(pyz_bytes[toc_pos:])
# find sessions module
for name, (typecode, offset, length) in toc:
    if name == "main":
        print("FOUND:", name, typecode, offset, length); print("flag", flag)

# dump
blob, archive_start, entries = read_exe(r"D:\WeGaming 4\WE-Gaming\WE-Gaming-2.6.8.exe")
for name, entry_offset, data_length, uncompressed, flag, typecode in entries:
    if name == "main":
        data = blob[archive_start+entry_offset:archive_start+entry_offset+data_length]
        if flag == 1:
            import zlib
            data = zlib.decompress(data)
        open(r"D:\WeGaming 4\_tmpout\main_data.bin","wb").write(data)
        print("written", len(data), "flag", flag)
