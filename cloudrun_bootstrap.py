from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
from app.private_cos import BUCKET,client
import os, tempfile, time
digest='3f2211309b4db7eb31897941cc62a6093fa579472a0c0e6c8056252d0c410028'
def unpack(digest, key):
    with tempfile.TemporaryFile() as f:
        h=sha256()
        result=client().get_object(Bucket=BUCKET,Key=key)
        with result['Body'].get_raw_stream() as stream:
            while block:=stream.read(1024*1024):
                f.write(block)
                h.update(block)
        if h.hexdigest()!=digest:
            raise ValueError()
        with ZipFile(f) as z:
            for name in z.namelist():
                if Path(name).name!=name or name in (".",".."):
                    raise ValueError()
                (Path('app/public_export')/name).write_bytes(z.read(name))
for attempt in range(2):
    try:
        Path('app/public_export').mkdir(exist_ok=True)
        unpack('97f3793843aac7d71f7f65a69bf2938d51f2fdb88c117478a729fd2ef173d5f0', 'weibo-media/public-export/snapshot+97f3793843aac7d71f7f65a69bf2938d51f2fdb88c117478a729fd2ef173d5f0.zip')
        unpack(digest, 'weibo-media/previews/'+digest+'.zip')
        break
    except Exception as exc:
        print('Thumbnail initialization failed',type(exc).__name__)
        if attempt:
            os.environ['PUBLIC_ARCHIVE']='0'
        else:
            time.sleep(1)
os.execvp('uvicorn',['uvicorn','app.main:app','--host','0.0.0.0','--port',os.getenv('PORT','9000')])
