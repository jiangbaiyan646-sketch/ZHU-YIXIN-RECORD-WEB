import assert from 'node:assert/strict';

const eventForm = {};
const albumForm = {};
const eventList = {listeners: {}, addEventListener(type, handler) { this.listeners[type] = handler; }};
const albumList = {listeners: {}, addEventListener(type, handler) { this.listeners[type] = handler; }};
const report = {textContent: ''};
const elements = {
  '#event-form': eventForm,
  '#album-form': albumForm,
  '#event-list': eventList,
  '#album-list': albumList,
  '#chronicle-report': report,
};
const requests = [];

global.document = {querySelector(selector) { return elements[selector]; }};
global.FormData = class { constructor(form) { this.form = form; }};
let confirmMessage = '';
global.confirm = (message) => {
  confirmMessage = message;
  return true;
};
global.window = {confirm: global.confirm};
global.fetch = async (url, options = {}) => {
  requests.push({url, options});
  if (url === '/admin/chronicle/data') {
    return {json: async () => ({events: [], albums: []})};
  }
  return {ok: true, json: async () => ({updated: true})};
};

await import('../app/static/admin_chronicle.js');
await new Promise((resolve) => setTimeout(resolve, 0));

const editedRow = {dataset: {id: '42'}, matches: (selector) => selector === '.chronicle-admin-row'};
await eventList.listeners.submit({target: editedRow, preventDefault() {}});

assert.deepEqual(requests.find((request) => request.url === '/admin/chronicle/events/42'), {
  url: '/admin/chronicle/events/42',
  options: {method: 'PUT', body: new FormData(editedRow)},
});

const deleteButton = {dataset: {eventDelete: ''}, closest: (selector) => selector === '.chronicle-admin-row' ? editedRow : null};
await eventList.listeners.click({target: deleteButton});

assert.match(confirmMessage, /确定删除/);
assert.equal(requests.find((request) => request.url === '/admin/chronicle/events/42' && request.options.method === 'DELETE')?.options.method, 'DELETE');
