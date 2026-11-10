// Syntax and rendering tests for the actual embedded pages, without a device.
import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const dir = new URL('../main/', import.meta.url);
for (const filename of ['index.html', 'setup.html']) {
  const html = fs.readFileSync(new URL(filename, dir), 'utf8');
  for (const [, script] of html.matchAll(/<script>([\s\S]*?)<\/script>/g)) new vm.Script(script, {filename});
}
const elements = new Map();
function element(id) {
  if (!elements.has(id)) elements.set(id, {textContent:'', style:{}, removeAttribute(key){delete this[key];}});
  return elements.get(id);
}
const script = fs.readFileSync(new URL('index.html',dir),'utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
const context = {
  document:{getElementById:element}, location:{hostname:'192.0.2.1'}, window:{addEventListener(){}},
  setTimeout(){}, performance:{now:()=>0},
  fetch:async()=>({json:async()=>({battery_valid:true,battery_low:true,battery_percent:5,battery_mv:3450,camera_active:false,rssi:-65,fps:0,kbps:0})}),
};
vm.runInNewContext(script,context);
await new Promise(resolve=>setImmediate(resolve));
assert.match(element('battery').textContent,/5 %.*3\.45 V.*Bitte laden/);
assert.equal(element('video').src,undefined,'camera must not start on page load');
element('toggle').onclick();assert.equal(element('video').src,'http://192.0.2.1:81/stream');
element('toggle').onclick();assert.equal(element('video').src,undefined);
assert.match(element('camera').textContent,/Power-down/);
console.log('Embedded page syntax, battery display, explicit stream start/stop: passed.');
