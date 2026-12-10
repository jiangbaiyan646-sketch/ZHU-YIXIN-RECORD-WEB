const eventsRoot = document.querySelector('#chronicle-events');
const albumsRoot = document.querySelector('#chronicle-albums-preview');
const viewer = document.querySelector('#chronicle-preview-viewer');

fetch('/api/chronicle/events').then(r => r.json()).then(events => {
  eventsRoot.innerHTML = events.map(e => `<article class="chronicle-event"><time>${e.date}</time><div><h3>${e.title}</h3>${e.description ? `<p>${e.description}</p>` : ''}</div></article>`).join('') || '<p class="empty-state">资料正在整理中。</p>';
});

fetch('/api/chronicle/albums').then(r => r.json()).then(albums => {
  albumsRoot.innerHTML = albums.length
    ? `<div class="chronicle-grid">${albums.map(a => `<button class="chronicle-card" data-album="${a.id}"><img src="${a.images.find(i => i.id === a.cover_image_id).url}"><strong>${a.title}</strong><span>${a.month}</span></button>`).join('')}</div>`
    : '<p class="empty-state">官方照正在整理中。</p>';

  let album;
  let index = 0;
  let restoreY = 0;
  let originalBodyStyle;
  const image = viewer.querySelector('img');
  const caption = viewer.querySelector('p');
  const prev = viewer.querySelector('[data-prev]');
  const next = viewer.querySelector('[data-next]');

  function show() {
    const item = album.images[index];
    image.src = item.url;
    caption.textContent = `${album.title} · ${album.month} · ${index + 1}/${album.images.length}`;
    prev.hidden = next.hidden = album.images.length <= 1;
  }

  function lockBackground() {
    restoreY = window.scrollY;
    const style = document.body.style;
    originalBodyStyle = {
      position: style.position,
      top: style.top,
      left: style.left,
      right: style.right,
      width: style.width,
    };
    style.position = 'fixed';
    style.top = `-${restoreY}px`;
    style.left = '0';
    style.right = '0';
    style.width = `${document.documentElement.clientWidth}px`;
  }

  function unlockBackground() {
    Object.assign(document.body.style, originalBodyStyle);
    window.scrollTo(0, restoreY);
  }

  albumsRoot.querySelectorAll('[data-album]').forEach(button => {
    button.onclick = () => {
      album = albums.find(a => a.id == button.dataset.album);
      index = 0;
      show();
      lockBackground();
      viewer.showModal();
    };
  });
  viewer.addEventListener('close', unlockBackground);
  viewer.querySelector('[data-close]').onclick = () => viewer.close();
  prev.onclick = () => { index = (index - 1 + album.images.length) % album.images.length; show(); };
  next.onclick = () => { index = (index + 1) % album.images.length; show(); };
});
