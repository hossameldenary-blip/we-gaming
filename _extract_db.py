import struct, marshal, zlib, os, sys

HERE = "D:/WeGaming 4"
EXE = os.path.join(HERE, "WE-Gaming", "WE-Gaming-2.6.3.exe")
MAGIC = b"MEI\x0c\x0b\n\x0b\x0e"
COOKIE_FORMAT = "!8sIIII64s"
COOKIE_LENGTH = struct.calcsize(COOKIE_FORMAT)

def read_exe(path):
    with open(path,"rb") as fp: blob=fp.read()
    cookie_start = blob.rfind(MAGIC)
    magic, archive_length, toc_offset, toc_length, pyvers, pylib = struct.unpack(COOKIE_FORMAT, blob[cookie_start:cookie_start+COOKIE_LENGTH])
    archive_start = cookie_start + COOKIE_LENGTH - archive_length
    toc_region = blob[archive_start+toc_offset:archive_start+toc_offset+toc_length]
    entries=[]
    pos=0
    while pos < len(toc_region):
        entry_length, entry_offset, data_length, uncompressed, flag, typecode = struct.unpack("!IIIIBc", toc_region[pos:pos+struct.calcsize("!IIIIBc")])
        name_length = entry_length - struct.calcsize("!IIIIBc")
        name = toc_region[pos+struct.calcsize("!IIIIBc"):pos+struct.calcsize("!IIIIBc")+name_length].rstrip(b"\x00").decode("utf-8")
        entries.append((name, entry_offset, data_length, uncompressed, flag, typecode.decode("ascii")))
        pos += entry_length
    return blob, archive_start, pyvers, pylib, entries

blob, archive_start, pyvers, pylib, entries = read_exe(EXE)
pyz_entry = next(e for e in entries if e[0]=="PYZ.pyz")
pyz_bytes = blob[archive_start+pyz_entry[1]:archive_start+pyz_entry[1]+pyz_entry[2]]
toc_pos = struct.unpack("!i", pyz_bytes[8:12])[0]
toc = marshal.loads(pyz_bytes[toc_pos:])
# find db module
for name,(tc,off,length) in toc:
    if "db" in name.lower():
        print("MODULE:", name)
# extract hossgaming.db
target = "hossgaming.db"
for name,(tc,off,length) in toc:
    if name == target:
        code = marshal.loads(zlib.decompress(pyz_bytes[off:off+length]))
        src = None
        try:
            import dis, decompile
        except Exception:
            pass
        # write code object repr
        out = "D:/WeGaming 4/_db_methods.txt"
        with open(out,"w",encoding="utf-8") as f:
            f.write("co_names:\n")
            for n in code.co_names:
                f.write(n+"\n")
            f.write("\nco_consts code names:\n")
            for c in code.co_consts:
                if hasattr(c,"co_name"):
                    f.write("FUNC "+c.co_name+"\n")
        print("written", out)
        break
else:
    print("db module not found")
    # print names containing db
    for name,_ in toc:
        if "db" in name:
            print("  ", name)
