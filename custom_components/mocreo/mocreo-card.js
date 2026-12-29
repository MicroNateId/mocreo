const METRICS = {
  temperature: { label: 'Temp', css: 'temp-val' },
  humidity: { label: 'Humidity', css: 'humidity-val' },
  battery: { label: 'Battery', css: 'battery-val' },
};

const escapeHtml = value => String(value).replace(
  /[&<>"']/g,
  c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
);

class MocreoCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
  }

  static getStubConfig() {
    return {};
  }

  static getConfigElement() {
    return document.createElement('div');
  }

  setConfig(config) {
    this._config = config;
    this.render();
  }

  set hass(hass) {
    this._hass = hass;
    this.render();
  }

  render() {
    if (!this._hass) return;
    
    const root = this.shadowRoot;
    const states = this._hass.states || {};
    
    // Use the entity registry, not names: users rename devices and rooms freely.
    const devices = {};
    Object.values(this._hass.entities || {}).forEach(entry => {
      if (entry.platform !== 'mocreo' || !entry.device_id) return;

      const stateObj = states[entry.entity_id];
      if (!stateObj) return;

      if (!devices[entry.device_id]) {
        const device = (this._hass.devices || {})[entry.device_id] || {};
        devices[entry.device_id] = {
          name: device.name_by_user || device.name || 'MOCREO device',
          online: false,
          leak: false,
          hasReadings: false,
          metrics: {},
        };
      }

      const dev = devices[entry.device_id];
      const { device_class: deviceClass, unit_of_measurement: unit } = stateObj.attributes;

      if (deviceClass === 'connectivity') {
        dev.online = stateObj.state === 'on';
      } else if (deviceClass === 'moisture') {
        dev.leak = stateObj.state === 'on';
      } else if (METRICS[deviceClass]) {
        dev.hasReadings = true;
        if (stateObj.state !== '' && !isNaN(Number(stateObj.state))) {
          dev.metrics[deviceClass] = `${stateObj.state}${unit || ''}`;
        }
      }
    });

    // Sensors first, then devices without readings (hubs), each by name.
    const sorted = Object.values(devices).sort(
      (a, b) => b.hasReadings - a.hasReadings || a.name.localeCompare(b.name)
    );
    const totalDevices = sorted.length;
    const onlineCount = sorted.filter(dev => dev.online).length;

    let devicesHtml = sorted.map(dev => {
      let metricsHtml = Object.keys(METRICS)
        .filter(key => dev.metrics[key] !== undefined)
        .map(key => `
          <div class="metric-box">
            <span class="metric-label">${METRICS[key].label}</span>
            <span class="metric-val ${METRICS[key].css}">${escapeHtml(dev.metrics[key])}</span>
          </div>
        `).join('');
      if (dev.hasReadings && metricsHtml === '') {
        metricsHtml = '<span class="no-data">Unavailable</span>';
      }

      return `
        <div class="device-card">
          <div class="device-name">
            <span>${escapeHtml(dev.name)}</span>
            <span>
              ${dev.leak ? '<span class="status-badge offline">Leak</span>' : ''}
              <span class="status-badge ${dev.online ? 'online' : 'offline'}">${dev.online ? 'Online' : 'Offline'}</span>
            </span>
          </div>
          <div class="metrics-grid">
            ${metricsHtml}
          </div>
        </div>
      `;
    }).join('');

    if (devicesHtml === '') {
      devicesHtml = '<div style="color:#94a3b8; grid-column: 1/-1; text-align: center; padding: 20px;">No MOCREO devices found</div>';
    }

    root.innerHTML = `
      <style>
        :host {
          display: block;
        }
        ha-card {
          background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
          border-radius: 16px;
          color: #f8fafc;
          padding: 18px;
          box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.3);
          border: 1px solid rgba(255, 255, 255, 0.1);
          font-family: 'Inter', system-ui, -apple-system, sans-serif;
          display: block;
        }
        .header {
          display: flex;
          align-items: center;
          justify-content: space-between;
          margin-bottom: 16px;
          padding-bottom: 12px;
          border-bottom: 1px solid rgba(255, 255, 255, 0.1);
        }
        .title-group {
          display: flex;
          align-items: center;
          gap: 10px;
        }
        .title {
          font-size: 1.2rem;
          font-weight: 700;
          color: #38bdf8;
        }
        .summary-badge {
          font-size: 0.8rem;
          padding: 4px 10px;
          border-radius: 12px;
          background: rgba(56, 189, 248, 0.15);
          color: #38bdf8;
          border: 1px solid rgba(56, 189, 248, 0.3);
          font-weight: 600;
        }
        .device-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
          gap: 12px;
        }
        .device-card {
          background: rgba(30, 41, 59, 0.7);
          border-radius: 12px;
          padding: 14px;
          border: 1px solid rgba(255, 255, 255, 0.08);
          transition: all 0.2s ease;
        }
        .device-card:hover {
          border-color: rgba(56, 189, 248, 0.4);
          transform: translateY(-2px);
        }
        .device-name {
          font-weight: 600;
          font-size: 0.95rem;
          margin-bottom: 12px;
          display: flex;
          align-items: center;
          justify-content: space-between;
          color: #f1f5f9;
        }
        .status-badge {
          font-size: 0.75rem;
          padding: 2px 8px;
          border-radius: 10px;
          font-weight: 600;
        }
        .online { background: rgba(34, 197, 94, 0.2); color: #4ade80; border: 1px solid rgba(74, 222, 128, 0.3); }
        .offline { background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.3); }
        .metrics-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(60px, 1fr));
          gap: 6px;
          text-align: center;
        }
        .metric-box {
          background: rgba(15, 23, 42, 0.6);
          padding: 6px 4px;
          border-radius: 8px;
          border: 1px solid rgba(255, 255, 255, 0.04);
        }
        .metric-label {
          display: block;
          font-size: 0.7rem;
          color: #94a3b8;
          text-transform: uppercase;
          margin-bottom: 2px;
        }
        .metric-val {
          font-weight: 700;
          font-size: 0.9rem;
        }
        .temp-val { color: #38bdf8; }
        .humidity-val { color: #818cf8; }
        .battery-val { color: #facc15; }
        .no-data { font-size: 0.8rem; color: #94a3b8; }
      </style>
      <ha-card>
        <div class="header">
          <div class="title-group">
            <span class="title">MOCREO Environmental Sensors</span>
          </div>
          <span class="summary-badge">${onlineCount} / ${totalDevices} Online</span>
        </div>
        <div class="device-grid">
          ${devicesHtml}
        </div>
      </ha-card>
    `;
  }

  getCardSize() {
    return 3;
  }
}

if (!customElements.get('mocreo-card')) {
  customElements.define('mocreo-card', MocreoCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some(c => c.type === 'mocreo-card')) {
  window.customCards.push({
    type: 'mocreo-card',
    name: 'MOCREO IoT Family Card',
    description: 'A custom card to display all MOCREO environmental sensors and live metrics.'
  });
}
