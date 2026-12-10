import assert from 'node:assert/strict';

const album = {id: 1, title: 'GNZ', month: '2021-06', cover_image_id: 1, images: [
  {id: 1, url: '/one.jpg'}, {id: 2, url: '/two.jpg'},
]};
const scrollPosition = 4800;
const bodyStyle = {position: '', top: '', left: '', right: '', width: ''};
const windowState = {
  scrollY: scrollPosition,
  scrollTo(_x, y) { this.scrollY = y; },
  requestAnimationFrame(callback) { callback(); },
};
const backgroundTop = () =>
  bodyStyle.position === 'fixed' ? Number.parseInt(bodyStyle.top, 10) : -windowState.scrollY;

const cover = {dataset: {album: '1'}};
const albumsRoot = {
  innerHTML: '',
  querySelectorAll() { return [cover]; },
};
const image = {src: ''};
const caption = {textContent: ''};
const close = {};
const prev = {hidden: false};
const next = {hidden: false};
const viewer = {
  open: false,
  listeners: {},
  querySelector(selector) { return ({img: image, p: caption, '[data-close]': close, '[data-prev]': prev, '[data-next]': next})[selector]; },
  showModal() {
    this.open = true;
    windowState.scrollY = 0; // Browser focuses the dialog and scrolls the document.
  },
  close() {
    this.open = false;
    this.listeners.close();
  },
  addEventListener(type, handler) { this.listeners[type] = handler; },
};

global.window = windowState;
global.requestAnimationFrame = windowState.requestAnimationFrame;
global.document = {
  body: {style: bodyStyle},
  documentElement: {clientWidth: 1200},
  querySelector(selector) {
    return ({'#chronicle-events': {innerHTML: ''}, '#chronicle-albums-preview': albumsRoot, '#chronicle-preview-viewer': viewer})[selector];
  },
};
global.fetch = async (url) => ({json: async () => url.endsWith('/events') ? [] : [album]});

await import('../app/static/chronicle.js');
await new Promise((resolve) => setTimeout(resolve, 0));

const originalTop = backgroundTop();
cover.onclick();
assert.equal(viewer.open, true);
assert.equal(backgroundTop(), originalTop, 'opening the viewer must not move the background');
next.onclick();
assert.equal(backgroundTop(), originalTop, 'switching photos must not move the background');
close.onclick();
assert.equal(backgroundTop(), originalTop, 'closing the viewer must leave the page at the original position');
assert.equal(windowState.scrollY, scrollPosition);
