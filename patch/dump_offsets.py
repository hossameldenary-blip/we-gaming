import struct

PATCHED = r"D:\WE-Gaming-Setup\patch\WE-Gaming-patched.exe"
ORIG = r"D:\WE-Gaming-Setup\app\WE-Gaming\WE-Gaming.exe"

for label, path in (("orig", ORIG), ("patched", PATCHED)):
    blob = open(path, "rb").read()
    start = blob.rfind(b"MEI\014\013\012\013\016")
    magic, archive_length, toc_offset, toc_length, pyvers, pylib = struct.unpack(
        "!8sIIII64s", blob[start : start + 88]
    )
    archive_start = start + 88 - archive_length
    print(
        f"{label}: size={len(blob)} cookie@{start} archive_start={archive_start} "
        f"archive_len={archive_length} toc_offset={toc_offset} toc_len={toc_length}"
    )
    p = archive_start + 27356
    print(f"  bytes@{p}: {blob[p:p+16]!r}")
    print(f"  end-of-archive check: {archive_start + archive_length == len(blob)}")
