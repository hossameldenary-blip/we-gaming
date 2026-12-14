import struct, marshal, zlib, os
HERE="D:/WeGaming 4"
blob=open(os.path.join(HERE,"WE-Gaming","WE-Gaming-2.6.13.exe"),"rb").read()
MAGIC=b"MEI\014\013\012\013\016"
cs=blob.rfind(MAGIC)
magic,al,off,tl,pyvers,pylib=struct.unpack("!8sIIII64s",blob[cs:cs+struct.calcsize("!8sIIII64s")])
archive_start=cs+struct.calcsize("!8sIIII64s")-al
# parse toc
toc_region=blob[archive_start+off:archive_start+off+tl]
TOC_ENTRY_FORMAT="!IIIIBc"
TOC_ENTRY_LENGTH=struct.calcsize(TOC_ENTRY_FORMAT)
pos=0; entries=[]
while pos<len(toc_region):
    el,eo,dl,uc,flag,tc=struct.unpack(TOC_ENTRY_FORMAT,toc_region[pos:pos+TOC_ENTRY_LENGTH])
    nl=el-TOC_ENTRY_LENGTH
    name=struct.unpack(f"{nl}s",toc_region[pos+TOC_ENTRY_LENGTH:pos+TOC_ENTRY_LENGTH+nl])[0].rstrip(b"\0").decode()
    entries.append((name,eo,dl,uc,flag,tc.decode()))
    pos+=el
# find PYZ
pyz_e=[e for e in entries if e[0]=="PYZ.pyz"][0]
pyz=blob[archive_start+pyz_e[1]:archive_start+pyz_e[1]+pyz_e[2]]
toc_pos=struct.unpack("!i",pyz[8:12])[0]
toc=marshal.loads(pyz[toc_pos:])
# find sessions module
names=[n for n,_ in toc]
target="hossgaming.pages.sessions"
print("has", target in names)
# also search
for n,_ in toc:
    if "sessions" in n.lower():
        print(n)
# extract
entry=dict(toc)[target]
code_blob=zlib.decompress(pyz[entry[1]:entry[1]+entry[2]])
code=marshal.loads(code_blob)
# disassemble to file
import dis, io
out = io.StringIO()
# dis.dis signature changed; capture via redirect
import contextlib
with contextlib.redirect_stdout(out):
    dis.dis(code)
src=dis.Bytecode(code)
# Try to get source? no. Instead dump constants strings maybe.
open(os.path.join(HERE,"_sessions_dis.txt"),"w",encoding="utf-8").write(out.getvalue())
print("written")
# Also try decompile via decompyle? not available.
# Dump code object names
print("consts sample:", [c for c in code.co_consts if isinstance(c,str)][:50])
# Save code object for later
import pickle
with open(os.path.join(HERE,"_sessions_code.pkl"),"wb") as f:
    pickle.dump(code,f)
print("done")
