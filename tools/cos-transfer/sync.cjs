const fs = require('node:fs')
const path = require('node:path')
const crypto = require('node:crypto')
const {setTimeout: sleep} = require('node:timers/promises')
const bucket = require('./bucket.cjs')
const data = path.resolve(__dirname,'../../data')
const source = path.join(data,'backup-restored-20261207','data')
const dir = path.join(data,'cos-transfer')
const types = {'.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png','.gif':'image/gif','.webp':'image/webp'}
const groups = ['quiz-media','weibo-media','chronicle-media','message-avatar-media']
function inventory() {
  const files=[]
  for(const group of groups) {
    const base=path.join(source,group)
    if(fs.lstatSync(base).isSymbolicLink()) throw Error('UnsafePath')
    const start=files.length
    function walk(folder) {
      for(const item of fs.readdirSync(folder,{withFileTypes:true})) {
        const file=path.join(folder,item.name)
        if(item.isDirectory()) { walk(file); continue }
        const mime=types[path.extname(file).toLowerCase()]
        if(!item.isFile() || !mime) continue
        const key=path.relative(source,file).split(path.sep).join('/')
        const size=fs.statSync(file).size
        if(!size || size>32*1024*1024) throw Error('InvalidBackupFile')
        files.push({file,key,size,mime,group})
      }
    }
    walk(base)
    if(start===files.length) throw Error('MissingBackup')
  }
  return files.sort((a,b)=>groups.indexOf(a.group)-groups.indexOf(b.group)||a.size-b.size)
}
function check(files,map) {
  const pending=[],bad=[]
  for(const f of files) {
    const obj=map.get(f.key)
    if(!obj) {pending.push(f); continue}
    if(!f.hash) f.hash=crypto.createHash('md5').update(fs.readFileSync(f.file)).digest('hex')
    if(Number(obj.Size)!==f.size || String(obj.ETag).replaceAll('"','').toLowerCase()!==f.hash) bad.push(f)
  }
  return {pending,bad}
}
function report(files,map) {
  const {pending,bad}=check(files,map)
  const lines=['状态\t路径\t字节']
  for(const [label,items] of [['缺失',pending],['需核查，未覆盖',bad]]) {
    for(const f of items) lines.push([label,f.key,f.size].join('\t'))
  }
  fs.writeFileSync(path.join(dir,'待处理.txt'),'\ufeff'+lines.join('\r\n'))
  console.log('总数',files.length,'已校验',files.length-pending.length-bad.length,'缺失',pending.length,'需核查',bad.length)
  return {pending,bad}
}
async function put(f) {
  const Body=fs.readFileSync(f.file)
  if(Body.length!==f.size) throw Error('LocalFileChanged')
  const hash=crypto.createHash('md5').update(Body).digest()
  const client=await bucket.connect()
  await client.putObject({...bucket.target,Key:f.key,Body,ContentType:f.mime,
    Headers:{'x-cos-forbid-overwrite':'true','Content-MD5':hash.toString('base64')}})
  f.hash=hash.toString('hex')
}
async function scan() {
  for(const delay of [0,3000,10000,30000]) {
    await sleep(delay)
    try {return await bucket.list()} catch(e) {
      if([401,403,404].includes(e.statusCode)||delay===30000||e.message==='LoginRequired') throw e
      console.log('读取 COS 清单失败，等待重试',bucket.describe(e))
    }
  }
}
async function main(mode) {
  if(!['check','sample','upload'].includes(mode)) throw Error('InvalidMode')
  console.log('独立 COS',bucket.target.Bucket,'正在读取本地和云端清单…')
  fs.mkdirSync(dir,{recursive:true})
  const files=inventory()
  let state=report(files,await scan())
  if(mode==='check'||!state.pending.length) return
  const selected=mode==='sample'?state.pending.slice(0,1):state.pending
  const start=Date.now()
  let bytes=0, done=0
  for(const delay of [0,5,15,30,60,90,120,180]) {
    if(delay) {
      console.log('等待',delay,'秒，随后自动复核重试')
      await sleep(delay*1000)
      state=report(files,await scan())
    }
    const missing=new Set(state.pending)
    const queue=selected.filter(f=>missing.has(f))
    if(!queue.length) break
    let cursor=0,stop,streak=0
    async function worker() {
      while(!stop && cursor<queue.length) {
        const f=queue[cursor++]
        console.log('本轮',cursor,'/',queue.length,f.key)
        let result='上传返回成功'
        try {
          await put(f)
          done++
          bytes+=f.size
          streak=0
        } catch(e) {
          result=bucket.describe(e)
          console.log('待复核',result)
          if([401,403,404].includes(e.statusCode)||e.message==='LoginRequired') stop=e
          if(++streak>=5) {streak=0; await sleep(30000)}
        }
        fs.appendFileSync(path.join(dir,'过程.log'),[new Date().toISOString(),result,f.key].join('\t')+'\n')
        const rate=bytes*1000/Math.max(1,Date.now()-start)
        console.log('已返回成功',done,'平均',Math.round(rate/1024),'KB/s，最终以复核为准')
      }
    }
    await Promise.all([worker(),worker(),worker()])
    if(stop) throw stop
    state=report(files,await scan())
    if(!state.pending.some(f=>selected.includes(f))) break
  }
  const left=selected.filter(f=>state.pending.includes(f)||state.bad.includes(f))
  if(left.length) throw Error('Incomplete')
  console.log(mode==='sample'?'试传核对通过':'本次新增文件核对通过',selected.length,'个')
  if(state.bad.length) console.log('仍有同名文件需要核查，详见待处理.txt')
}
module.exports={inventory,check,main}
if(require.main===module) main(process.argv[2]||'check').catch(e=>{
  console.error('已暂停，重新打开可继续',bucket.describe(e))
  process.exitCode=1
})
