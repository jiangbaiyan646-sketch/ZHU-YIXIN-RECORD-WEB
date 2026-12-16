const assert = require('node:assert/strict');
global.window = global;
if (process.env.TEST_PORT) global.document = {currentScript:{dataset:{selection:"1"}}};
global.location = {origin:'http://127.0.0.1:' + (process.env.TEST_PORT || '8765')};
const nativeFetch = fetch;
global.fetch = url => nativeFetch(new URL(url, location.origin));
require('../app/static/archive.js');
(async () => {
  for (const path of ['stages','chronicle/albums','chronicle/events','messages?page=2&page_size=100','messages?order=asc&page_size=100','messages?q=生日&page_size=100','messages/media?page_size=100','messages/media?order=asc&page_size=100','weibo/account-a2286c5a/posts?page_size=50','weibo/account-a2286c5a/posts?q=生日&page_size=50']) {
    const url='/api/'+path.replace('media?', 'media?page=1&');
    const a=await (await archiveFetch(url)).json(), b=await (await fetch(url)).json();
    const ids = x => (Array.isArray(x)? x : x.items).map(row=>row.id);
    assert.deepEqual(ids(a), ids(b));
    console.log(path, a.total,b.total, ids(a).length,ids(b).length);
    if (a.total!==b.total || JSON.stringify(ids(a))!==JSON.stringify(ids(b))) {
      console.log('Mismatch',ids(a).slice(0,5),ids(b).slice(0,5));
      process.exitCode=1;
    }
  }
})();
