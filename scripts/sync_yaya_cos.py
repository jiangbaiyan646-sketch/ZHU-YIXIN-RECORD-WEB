"""Offline inventory by default. --upload requires server-side COS credentials."""
import argparse
import json
from .local_files import WORK
from app import yaya_cos

def sync(upload=False):
    inventory = json.loads((WORK/'yaya-map.json').read_text(encoding='utf-8'))
    files = []
    for url, relative in inventory.items():
        key = yaya_cos.key_for(url)
        if not key or key != "message-avatar-media/" + relative:
            raise ValueError("头像映射不一致")
        file = WORK/key
        if not file.is_file() or file.stat().st_size == 0:
            raise ValueError("缺少头像原件")
        files.append((key,file))
    print("头像已核对",len(files),"共",sum(f.stat().st_size for _,f in files),"字节")
    if upload:
        for key,file in files:
            if not yaya_cos.exists(key):
                yaya_cos.store(key,file.read_bytes())
            if not yaya_cos.exists(key):
                raise RuntimeError("上传后未找到头像")
        print("已核对 COS 头像",len(files))

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--upload',action='store_true')
    sync(parser.parse_args().upload)
