const fs=require("node:fs"), path=require("node:path"), crypto=require("node:crypto")
const bucket=require("./bucket.cjs")
const work=path.resolve(__dirname,"../../data/local-preview")
async function sync(){
  const map=JSON.parse(fs.readFileSync(path.join(work,"yaya-map.json"),"utf8"))
  const before=await bucket.list(), client=await bucket.connect()
  const checks=[]
  let written=0
  for(const [url,file] of Object.entries(map)){
    const hash=crypto.createHash('sha256').update(url).digest('hex')
    if(!/^yaya\/[a-f0-9]{64}\.(jpg|gif|webp|png)$/.test(file)||!file.includes(hash)) throw Error('BadName')
    const Key='message-avatar-media/'+file
    const Body=fs.readFileSync(path.join(work,Key))
    const md5=crypto.createHash('md5').update(Body).digest()
    if(!before.has(Key)&&process.argv.includes('--upload')){
      await client.putObject({...bucket.target,Key,Body,ContentType:'image/'+file.split('.').pop().replace('jpg','jpeg'),
        Headers:{'x-cos-forbid-overwrite':'true','Content-MD5':md5.toString('base64')}})
      written++
    }
    checks.push([Key,md5.toString("hex")])
  }
  const after=written?await bucket.list():before
  const ok=checks.filter(([key,hash])=>after.get(key)?.ETag.replaceAll('"','')===hash).length
  console.log({written,verified:ok,total:after.size})
  if(ok!==checks.length) process.exitCode=1
}
sync().catch(e=>{console.error(bucket.describe(e));process.exitCode=1})
