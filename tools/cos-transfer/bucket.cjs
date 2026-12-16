const COS = require('cos-nodejs-sdk-v5')
const target = {Bucket: 'zhuyixin-media-1379696668', Region: 'ap-shanghai'}
let client, refresh = 0
async function connect() {
  if (client && Date.now() < refresh) return client
  const {AuthSupervisor} = require('@cloudbase/toolbox')
  const c = await AuthSupervisor.getInstance({cache:false, timeout:30000}).getLoginState()
  if (!c?.secretId || !c.secretKey || !c.token) throw Error('LoginRequired')
  client = new COS({SecretId:c.secretId, SecretKey:c.secretKey, SecurityToken:c.token,
                    Protocol:'https:', Timeout:300000, KeepAlive:true})
  refresh = Date.now()+300000
  return client
}
async function list() {
  const map = new Map()
  let Marker = ''
  for (;;) {
    const data = await (await connect()).getBucket({...target, Marker, MaxKeys:1000})
    if (!Array.isArray(data.Contents)) throw Error('InvalidList')
    for (const entry of data.Contents) map.set(entry.Key,entry)
    if (String(data.IsTruncated)==='false') return map
    if (!data.NextMarker || Marker===data.NextMarker) throw Error('InvalidPage')
    Marker=data.NextMarker
  }
}
function describe(e) {
  const name = e.error?.Code || e.code || e.message
  return [e.statusCode, /^[a-zA-Z_0-9.-]{1,55}$/.test(name)?name:'ConnectionError', e.headers?.['x-cos-request-id']].filter(Boolean).join(' ')
}
module.exports={list,connect,target,describe}
if(require.main===module) list().then(m=>console.log(target.Bucket,'objects',m.size)).catch(e=>{
  console.error(describe(e)); process.exitCode=1
})
