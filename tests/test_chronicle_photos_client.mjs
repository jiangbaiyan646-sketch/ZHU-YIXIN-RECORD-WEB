import assert from 'node:assert/strict';

const albums = [
  {id: 1, title: 'GNZ', month: '2021-06', cover_image_id: 1, images: [{id: 1, url: '/one.jpg'}]},
  {id: 2, title: 'SNH', month: '2026-09', cover_image_id: 2, images: [{id: 2, url: '/two.jpg'}, {id: 3, url: '/three.jpg'}]},
];
const covers = albums.map(album => ({dataset: {id: String(album.id)}}));
const image = {src: ''};
const caption = {textContent: ''};
const makeButton = () => ({hidden: false, listeners: {}, addEventListener(type, handler) { this.listeners[type] = handler; }});
const previous = makeButton();
const next = makeButton();
const close = makeButton();
const dialog = {
  open: false,
  querySelector(selector) {
    return ({img: image, p: caption, '[data-prev]': previous, '[data-next]': next, '[data-close]': close})[selector];
  },
  showModal() { this.open = true; },
  close() { this.open = false; },
};
const root = {
  innerHTML: '',
  querySelectorAll() { return covers; },
};
global.document = {querySelector(selector) { return selector === '#chronicle-albums' ? root : dialog; }};
global.fetch = async () => ({json: async () => albums});

await import('../app/static/chronicle_photos.js');
await new Promise(resolve => setTimeout(resolve, 0));

assert.match(root.innerHTML, /data-close aria-label="关闭公式照">× 关闭/);
assert.match(root.innerHTML, /data-prev aria-label="上一张公式照"/);
assert.match(root.innerHTML, /data-next aria-label="下一张公式照"/);

covers[0].onclick();
assert.equal(dialog.open, true);
assert.equal(previous.hidden, true);
assert.equal(next.hidden, true);
close.listeners.click();
assert.equal(dialog.open, false);

covers[1].onclick();
assert.equal(previous.hidden, false);
assert.equal(next.hidden, false);
assert.equal(caption.textContent, 'SNH · 2026-09 · 1/2');
next.listeners.click();
assert.equal(caption.textContent, 'SNH · 2026-09 · 2/2');
