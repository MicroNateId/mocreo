// Run with: node --test tests/frontend/mocreo-card.test.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const source = readFileSync(
  new URL('../../custom_components/mocreo/mocreo-card.js', import.meta.url),
  'utf8'
);

function renderCard(hass) {
  const registry = new Map();
  const context = {
    HTMLElement: class {
      attachShadow() {
        this.shadowRoot = { innerHTML: '' };
      }
    },
    customElements: { get: (k) => registry.get(k), define: (k, v) => registry.set(k, v) },
    window: {},
    document: {},
  };
  vm.runInNewContext(source, context);
  const card = new (registry.get('mocreo-card'))();
  card.setConfig({ type: 'custom:mocreo-card' });
  card.hass = hass;
  return card.shadowRoot.innerHTML;
}

function makeHass() {
  const hass = { states: {}, entities: {}, devices: {} };
  const add = (id, device, state, deviceClass, unit, platform = 'mocreo') => {
    hass.entities[id] = { entity_id: id, device_id: device, platform };
    hass.states[id] = {
      state,
      attributes: { friendly_name: id, device_class: deviceClass, unit_of_measurement: unit },
    };
  };
  const climate = (slug, device, name, temp, humidity, battery) => {
    hass.devices[device] = { id: device, name };
    add(`sensor.${slug}_temperature`, device, temp, 'temperature', '°F');
    add(`sensor.${slug}_humidity`, device, humidity, 'humidity', '%');
    add(`sensor.${slug}_battery`, device, battery, 'battery', '%');
    add(`binary_sensor.${slug}_online`, device, 'on', 'connectivity');
  };
  climate('master_bedroom_master_bed_temperature', 'd1', 'Master Bed Temperature', '68.0', '38.5', '100');
  climate('room_a', 'd2', "Alice's Bed Temperature", '66.7', '42.0', '98');
  climate('room_b', 'd3', "Bob's Bed Temperature", '67.1', '41.5', '81');
  hass.devices.hub = { id: 'hub', name: 'MOCREO LoRa Base' };
  add('binary_sensor.stairway_mocreo_lora_base_online', 'hub', 'on', 'connectivity');
  return { hass, add };
}

const count = (html) => html.split('class="device-card"').length - 1;

test('shows every MOCREO device, whatever its name, including the hub', () => {
  const html = renderCard(makeHass().hass);
  assert.equal(count(html), 4);
  for (const value of ['68.0°F', '66.7°F', '67.1°F', 'MOCREO LoRa Base', '4 / 4 Online']) {
    assert.ok(html.includes(value), `missing ${value}`);
  }
});

test('entities of other integrations do not affect the card', () => {
  const { hass, add } = makeHass();
  add('binary_sensor.master_bedroom_fan', 'fan', 'off', 'connectivity', undefined, 'other');
  hass.states['binary_sensor.master_bedroom_fan'].attributes.friendly_name = 'Master Bedroom Fan';
  const html = renderCard(hass);
  assert.equal(count(html), 4);
  assert.ok(html.includes('4 / 4 Online'));
});

test('a device without readings stays visible', () => {
  const { hass } = makeHass();
  for (const id of Object.keys(hass.states)) {
    if (id.includes('room_a')) hass.states[id].state = 'unavailable';
  }
  const html = renderCard(hass);
  assert.equal(count(html), 4);
  assert.ok(html.includes('3 / 4 Online'));
  assert.ok(html.includes('Unavailable'));
});

test('a leak is shown', () => {
  const { hass, add } = makeHass();
  hass.devices.leak = { id: 'leak', name: 'Basement' };
  add('binary_sensor.basement_water_leak', 'leak', 'on', 'moisture');
  assert.ok(renderCard(hass).includes('Leak'));
});

test('names are escaped, and a user-chosen name wins', () => {
  const { hass } = makeHass();
  hass.devices.d2.name_by_user = '<img src=x onerror=alert(1)>';
  const html = renderCard(hass);
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('&lt;img src=x onerror=alert(1)&gt;'));
});
