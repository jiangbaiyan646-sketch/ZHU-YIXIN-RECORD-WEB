// Included only in exported pages. The same UI can still use the live API.
(() => {
  const cache = new Map();
  const canSelect = globalThis.document?.currentScript?.dataset.selection === "1";
  let refreshing = false;
  function read(path) {
    if (!cache.has(path)) {
      if (cache.size > 30) cache.delete(cache.keys().next().value);
      cache.set(path, fetch('/archive/' + path + '.json').then(response => {
        if (response.status === 410 && !refreshing) {
          refreshing = true;
          location.reload();
        }
        if (!response.ok) throw new Error('读取归档失败');
        return response.json();
      }).catch(error => { cache.delete(path); throw error; }));
    }
    return cache.get(path);
  }

  async function messages(name, params) {
    const {days, chunk} = await read(name + '/index');
    const from = params.get('start_date'), to = params.get('end_date');
    const q = params.get('q')?.toLowerCase();
    const search = q ? await read('messages/search') : null;
    const indices = [];
    for (const [day, ranges] of Object.entries(days)) {
      if ((from && day < from) || (to && day > to)) continue;
      for (const [start, end] of ranges) {
        for (let i=start; i<end; i++) {
          if (!search || search[i].some(text => text.toLowerCase().includes(q))) indices.push(i);
        }
      }
    }
    indices.sort((a,b) => a-b);
    if (params.get('order') === 'asc') indices.reverse();
    const page = Number(params.get('page') || 1);
    const size = Number(params.get('page_size') || 100);
    const slice = indices.slice((page-1)*size, page*size);
    const parts = new Set(slice.map(i => Math.floor(i/chunk)));
    if (canSelect && search && parts.size > 2 && slice.length <= 100) {
      const response = await fetch('/archive/messages/selection?ids='+slice.join(','));
      if (response.ok) {
        return {items:await response.json(), page, total:indices.length, page_size:size, has_more:page*size<indices.length};
      }
      if (response.status === 410 && !refreshing) {
        refreshing = true;
        location.reload();
      }
      throw new Error('读取搜索结果失败');
    }
    const items = await Promise.all(slice.map(async i => {
      const rows = await read(name + '/' + Math.floor(i/chunk));
      return rows[i%chunk];
    }));
    return {items, page, total:indices.length, page_size:size, has_more:page*size<indices.length};
  }

  async function posts(path, id, params) {
    const rows = await read(path);
    if (id) return rows.find(row => String(row.id) === id);
    const exact = params.get('exact_date'), before = params.get('before_date');
    const query = params.get('q')?.trim().toLowerCase();
    const filtered = rows.filter(row => {
      const day = row.posted_at.slice(0,10);
      return (!exact || day===exact) && (!before || day<=before) &&
        (!query || row.text_content.toLowerCase().includes(query));
    });
    const offset = Number(params.get('cursor') || 0);
    const end = offset + Number(params.get('page_size') || 20);
    return {items:filtered.slice(offset,end), next_cursor:end<filtered.length ? String(end) : null};
  }

  window.archiveFetch = async input => {
    const {pathname, searchParams} = new URL(input, location.origin);
    const path = pathname.slice('/api/'.length);
    const match = path.match(/^(weibo\/[\w-]+\/posts)(?:\/(\d+))?$/);
    let data;
    if (match) data = await posts(match[1],match[2],searchParams);
    else if (path==='messages' || path==='messages/media') {
      data = await messages(path==='messages'?'messages':'gallery',searchParams);
    } else data = await read(path);
    return {ok:data!==undefined, json:async () => data};
  };
})();
