/* CampusFind AI — Interactive Leaflet campus map & location picker */
(() => {
  "use strict";

  const TILE_URL = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
  const TILE_ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';

  function createMap(el, center, zoom) {
    const hasCenter = center && center.lat != null && center.lng != null;
    const map = L.map(el, { scrollWheelZoom: true }).setView(hasCenter ? [center.lat, center.lng] : [20, 0], hasCenter ? (zoom || 17) : 2);
    L.tileLayer(TILE_URL, { attribution: TILE_ATTR, maxZoom: 19 }).addTo(map);
    return { map, hasCenter };
  }

  function pinIcon(cls, text) {
    return L.divIcon({ className: "", iconSize: [30, 30], iconAnchor: [15, 30], popupAnchor: [0, -28],
      html: `<div class="map-pin ${cls}"><span>${text}</span></div>` });
  }

  // ---------- Full interactive campus map (/map) ----------
  window.CFMap = {
    initExplorer(containerId, listId) {
      const el = document.getElementById(containerId);
      const listEl = document.getElementById(listId);
      if (!el || !window.L) return;

      let map, itemLayer, locLayer, allItems = [];

      const render = () => {
        const typeVal = document.getElementById("map-type")?.value || "";
        const catVal = document.getElementById("map-category")?.value || "";
        const filtered = allItems.filter((i) => (!typeVal || i.type === typeVal) && (!catVal || i.category === catVal));
        itemLayer.clearLayers();
        const coords = [];
        filtered.forEach((i) => {
          if (i.lat == null || i.lng == null) return;
          coords.push([i.lat, i.lng]);
          const marker = L.marker([i.lat, i.lng], { icon: pinIcon(i.type, i.type === "lost" ? "L" : "F") });
          const img = i.image ? `<img src="${CF.esc(i.image)}" style="width:100%;height:110px;object-fit:cover;border-radius:8px;margin-bottom:8px">` : "";
          marker.bindPopup(`
            <div style="min-width:210px;max-width:250px">
              ${img}
              <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:${i.type === "lost" ? "#fbbf24" : "#34d399"}">${i.type} · ${CF.esc(i.category)}</div>
              <div style="font-weight:700;font-size:14px;margin:2px 0 4px">${CF.esc(i.title)}</div>
              <div style="font-size:12px;opacity:.75;margin-bottom:8px">${CF.esc(i.location || "Pinned location")} · ${CF.esc(i.event_date)}</div>
              <a href="${CF.esc(i.url)}" class="btn btn-primary btn-sm btn-block">View details</a>
            </div>`);
          marker.addTo(itemLayer);
        });

        if (listEl) {
          listEl.innerHTML = filtered.length ? filtered.map((i) => `
            <a href="${CF.esc(i.url)}" class="list-row" style="padding:.65rem .5rem">
              <div class="thumb">${i.image ? `<img src="${CF.esc(i.image)}" style="width:100%;height:100%;object-fit:cover">` : `<i data-lucide="${CF.esc(i.icon)}"></i>`}</div>
              <div class="grow">
                <div class="fw-600 text-sm truncate">${CF.esc(i.title)}</div>
                <div class="text-xs muted">${CF.esc(i.location || "Pinned")} · ${CF.esc(i.event_date)}</div>
              </div>
              <span class="pill pill-${i.type}">${i.type}</span>
            </a>`).join("") : `<div class="empty" style="padding:1.5rem"><p class="muted text-sm">No mapped items match these filters.</p></div>`;
          CF.renderIcons(listEl);
        }
        return coords;
      };

      Promise.all([fetch("/api/map/locations").then((r) => r.json()), fetch("/api/map/items").then((r) => r.json())])
        .then(([locData, itemData]) => {
          const c = locData.campus || {};
          const res = createMap(el, { lat: c.latitude, lng: c.longitude }, c.zoom);
          map = res.map;
          locLayer = L.layerGroup().addTo(map);
          itemLayer = L.layerGroup().addTo(map);

          const locCoords = [];
          (locData.locations || []).forEach((l) => {
            if (l.lat == null || l.lng == null) return;
            locCoords.push([l.lat, l.lng]);
            L.marker([l.lat, l.lng], { icon: pinIcon("loc", "B") })
              .bindPopup(`<strong>${CF.esc(l.name)}</strong><br><span style="font-size:12px;opacity:.8">${CF.esc(l.description || l.kind)} · ${l.items} report(s)</span>`)
              .addTo(locLayer);
          });

          allItems = itemData.items || [];
          const itemCoords = render();
          const allCoords = [...locCoords, ...itemCoords];
          if (!res.hasCenter && allCoords.length) map.fitBounds(allCoords, { padding: [40, 40], maxZoom: 17 });
          if (!allCoords.length) {
            document.getElementById("map-unconfigured")?.classList.remove("hidden");
          }
          document.getElementById("map-type")?.addEventListener("change", render);
          document.getElementById("map-category")?.addEventListener("change", render);
        });
    },

    // ---------- Location picker on report form & admin locations ----------
    initPicker(containerId, { latInput, lngInput, selectEl, center, zoom } = {}) {
      const el = document.getElementById(containerId);
      if (!el || !window.L) return null;
      const latEl = document.getElementById(latInput || "latitude");
      const lngEl = document.getElementById(lngInput || "longitude");
      const sel = selectEl ? document.getElementById(selectEl) : null;

      const initLat = parseFloat(latEl?.value), initLng = parseFloat(lngEl?.value);
      const start = !isNaN(initLat) && !isNaN(initLng) ? { lat: initLat, lng: initLng } : center;
      const { map } = createMap(el, start, zoom || 17);

      let marker = null;
      const place = (lat, lng, pan = false) => {
        const la = Number(lat).toFixed(6), ln = Number(lng).toFixed(6);
        if (latEl) latEl.value = la;
        if (lngEl) lngEl.value = ln;
        if (marker) marker.setLatLng([la, ln]);
        else marker = L.marker([la, ln], { draggable: true }).addTo(map).on("dragend", (e) => {
          const p = e.target.getLatLng();
          place(p.lat, p.lng, false);
        });
        if (pan) map.setView([la, ln], Math.max(map.getZoom(), 16));
      };

      if (!isNaN(initLat) && !isNaN(initLng)) place(initLat, initLng, false);

      map.on("click", (e) => place(e.latlng.lat, e.latlng.lng, false));

      sel?.addEventListener("change", () => {
        const opt = sel.selectedOptions[0];
        const la = parseFloat(opt?.dataset.lat), ln = parseFloat(opt?.dataset.lng);
        if (!isNaN(la) && !isNaN(ln)) place(la, ln, true);
      });

      document.getElementById("clear-pin")?.addEventListener("click", () => {
        if (marker) { map.removeLayer(marker); marker = null; }
        if (latEl) latEl.value = "";
        if (lngEl) lngEl.value = "";
      });

      return { map, place };
    },
  };

  document.addEventListener("DOMContentLoaded", () => {
    const explorer = document.querySelector("[data-map-explorer]");
    if (explorer) window.CFMap.initExplorer(explorer.id, explorer.dataset.mapExplorer);

    document.querySelectorAll("[data-map-picker]").forEach((el) => {
      const lat = parseFloat(el.dataset.centerLat), lng = parseFloat(el.dataset.centerLng);
      window.CFMap.initPicker(el.id, {
        latInput: el.dataset.latInput || "latitude",
        lngInput: el.dataset.lngInput || "longitude",
        selectEl: el.dataset.selectEl || "location_id",
        center: !isNaN(lat) && !isNaN(lng) ? { lat, lng } : null,
        zoom: parseInt(el.dataset.zoom || "17", 10),
      });
    });
  });
})();
