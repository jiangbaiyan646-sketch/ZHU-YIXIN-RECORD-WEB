const assert = require('node:assert/strict');
global.window = global;
global.document = {currentScript:{dataset:{selection:"1"}}};
global.location = {origin:'http://127.0.0.1:'+process.env.TEST_PORT};
const nativeFetch = global.fetch;
let calls=0;
global.fetch = url => {
  assert.ok(url.startsWith('/archive/'));
  calls++;
  return nativeFetch(new URL(url,location.origin));
};
require('../app/static/archive.js');
(async()=>{
  const get = async path => (await archiveFetch('/api/'+path)).json();
  assert.equal((await get('stages')).length,1193);
  assert.equal((await get('messages?page=1')).total,109736);
  const count = calls;
  for(let i=2;i<=5;i++) assert.equal((await get('messages?page='+i)).items.length,100);
  assert.equal(calls,count);
  assert.equal((await get('messages?q=生日')).total,185);
  assert.equal(calls,count+2);
  assert.equal((await get('messages/media?page=1')).total,9476);
  assert.equal((await get('weibo/account-a2286c5a/posts?page_size=50')).items.length,50);
  assert.equal((await get('chronicle/albums')).length,27);
  console.log('Static requests',calls);
})();
