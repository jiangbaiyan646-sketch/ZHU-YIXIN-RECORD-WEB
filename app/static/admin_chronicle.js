const eventForm = document.querySelector('#event-form');
const albumForm = document.querySelector('#album-form');
const eventList = document.querySelector('#event-list');
const albumList = document.querySelector('#album-list');
const report = document.querySelector('#chronicle-report');
const esc = (value) => String(value ?? '').replace(/[&<>'"]/g, (character) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'}[character]));

async function load() {
  const data = await (await fetch('/admin/chronicle/data')).json();
  eventList.innerHTML = data.events.map((event) => `<form class="chronicle-admin-row" data-id="${event.id}"><input name="event_date" type="date" value="${event.date}"><input name="title" value="${esc(event.title)}"><textarea name="description">${esc(event.description)}</textarea><button>保存</button><button type="button" data-event-delete>删除</button></form>`).join('');
  albumList.innerHTML = data.albums.map((album) => `<section class="chronicle-admin-album" data-id="${album.id}"><h3>${esc(album.title)} <small>${album.month}</small> <button type="button" data-album-delete>删除整个图集</button></h3><form class="append"><input name="images" type="file" multiple required><button>追加图片</button></form><div class="chronicle-admin-images">${album.images.map((image) => `<figure data-image-id="${image.id}" draggable="${image.id !== album.cover_image_id}"><img src="${image.url}"><figcaption>${image.id === album.cover_image_id ? '当前封面' : '可拖动排序'}<button type="button" data-cover="${image.id}">设为封面</button></figcaption></figure>`).join('')}</div></section>`).join('');
}

eventForm.onsubmit = async (event) => {
  event.preventDefault();
  await fetch('/admin/chronicle/events', {method: 'POST', body: new FormData(eventForm)});
  eventForm.reset();
  load();
};

albumForm.onsubmit = async (event) => {
  event.preventDefault();
  report.textContent = '正在上传……';
  const response = await fetch('/admin/chronicle/albums', {method: 'POST', body: new FormData(albumForm)});
  report.textContent = response.ok ? '图集已建立。' : '上传失败';
  if (response.ok) {
    albumForm.reset();
    load();
  }
};

albumList.addEventListener('submit', async (event) => {
  if (!event.target.matches('.append')) return;
  event.preventDefault();
  await fetch(`/admin/chronicle/albums/${event.target.closest('section').dataset.id}/images`, {method: 'POST', body: new FormData(event.target)});
  load();
});

eventList.addEventListener('submit', async (event) => {
  if (!event.target.matches('.chronicle-admin-row')) return;
  event.preventDefault();
  const response = await fetch(`/admin/chronicle/events/${event.target.dataset.id}`, {method: 'PUT', body: new FormData(event.target)});
  report.textContent = response.ok ? '事件已保存。' : '保存失败，请检查日期和标题。';
  if (response.ok) load();
});

eventList.addEventListener('click', async (event) => {
  if (event.target.dataset.eventDelete === undefined) return;
  const row = event.target.closest('.chronicle-admin-row');
  if (!row || !window.confirm('确定删除这条生平事件吗？此操作无法恢复。')) return;
  const response = await fetch(`/admin/chronicle/events/${row.dataset.id}`, {method: 'DELETE'});
  report.textContent = response.ok ? '事件已删除。' : '删除失败，请重试。';
  if (response.ok) load();
});

albumList.addEventListener('click', async (event) => {
  const section = event.target.closest('section');
  if (!section) return;
  if (event.target.dataset.albumDelete !== undefined) {
    const title = section.querySelector('h3').childNodes[0].textContent.trim();
    if (!window.confirm(`确定删除“${title}”图集及其中全部照片吗？此操作无法恢复。`)) return;
    const response = await fetch(`/admin/chronicle/albums/${section.dataset.id}`, {method: 'DELETE'});
    report.textContent = response.ok ? '图集已删除。' : '删除失败，请重试。';
    if (response.ok) load();
    return;
  }
  if (event.target.dataset.cover) {
    await fetch(`/admin/chronicle/albums/${section.dataset.id}/cover`, {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({image_id: +event.target.dataset.cover})});
    load();
  }
});

let dragged;
albumList.addEventListener('dragstart', (event) => {
  dragged = event.target.closest('figure[draggable="true"]');
});
albumList.addEventListener('dragover', (event) => event.preventDefault());
albumList.addEventListener('drop', async (event) => {
  event.preventDefault();
  const target = event.target.closest('figure[draggable="true"]');
  if (!dragged || !target) return;
  target.before(dragged);
  const section = target.closest('section');
  const imageIds = [...section.querySelectorAll('figure')].map((figure) => +figure.dataset.imageId);
  await fetch(`/admin/chronicle/albums/${section.dataset.id}/image-order`, {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({image_ids: imageIds})});
  load();
});

load();
