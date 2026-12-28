"use strict";
/* Интерактивная панель НИР 3: инвесторская карточка, 8 сценариев,
 * кросс-валидация Urbanomy и дополнительные слои на карте Leaflet.
 */
(() => {
  let nir3Data = null;
  let spbLayer = null;
  let routesLayer = null;

  const zoneNames = {
    historic_center: "Исторический центр",
    city_middle: "Срединный пояс",
    suburb_periphery: "Пригород / периферия",
  };
  const zoneColors = {
    historic_center: "#c0392b",
    city_middle: "#c97a10",
    suburb_periphery: "#2b6cb0",
  };

  const nfmt = (v, d = 1) => {
    if (v === null || v === undefined || v === "" || Number.isNaN(Number(v)))
      return "—";
    return Number(v).toLocaleString("ru-RU", {
      minimumFractionDigits: d,
      maximumFractionDigits: d,
    });
  };

  function statusBadge(status) {
    const cls =
      status === "проходит"
        ? "nir3-pill ok"
        : status === "условно"
          ? "nir3-pill warn"
          : "nir3-pill no";
    return `<span class="${cls}">${esc(status || "—")}</span>`;
  }

  function renderCard() {
    if (!nir3Data || !nir3Data.cards.length) return;
    const sel = $("nir3Object").value || nir3Data.cards[0].id;
    const c =
      nir3Data.cards.find((x) => x.id === sel) || nir3Data.cards[0];

    const warningsHtml = c.key_warnings && c.key_warnings.length
      ? `<ul class="nir3-warnings">${c.key_warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>`
      : `<p class="hint">Критических ограничений по лучшему сценарию не выявлено.</p>`;

    $("nir3Card").innerHTML = `
      <div class="nir3-kpi-grid">
        <div class="nir3-kpi">
          <span class="nir3-kpi-label">Оценка лучшего сценария</span>
          <strong>${nfmt(c.best_score_100, 1)} / 100</strong>
          <small>${esc(c.best_scenario)}</small>
        </div>
        <div class="nir3-kpi">
          <span class="nir3-kpi-label">Оценка реставрации</span>
          <strong>${esc(c.restoration_range_mln)}</strong>
          <small>Лимит кредита ПП № 175: ${nfmt(c.loan_limit_mln_rub, 0)} млн ₽</small>
        </div>
        <div class="nir3-kpi">
          <span class="nir3-kpi-label">Выигрыш от льготы (NPV)</span>
          <strong>+${nfmt(c.subsidy_npv_gain_mln, 1)} млн ₽</strong>
          <small>NPV с TV (15 г.): ${nfmt(c.best_npv_with_tv_mln, 1)} млн ₽</small>
        </div>
        <div class="nir3-kpi">
          <span class="nir3-kpi-label">Пешком до метро (OSM)</span>
          <strong>${nfmt(c.walk_minutes_osm, 1)} мин</strong>
          <small>${esc(c.walk_station || "метро/ж/д вне радиуса 3,5 км")}</small>
        </div>
      </div>
      <div class="nir3-meta">
        <div><strong>Адрес:</strong> ${esc(c.address)} · <strong>Площадь:</strong> ${nfmt(c.area_sqm, 1)} м² (ЗУ ${nfmt(c.site_area_sqm, 0)} м²) · <strong>Зона:</strong> ${esc(zoneNames[c.urban_zone] || c.urban_zone || "—")} · <strong>k_risk (без потолка):</strong> ${nfmt(c.risk_multiplier_uncapped, 3)}</div>
        <div><strong>Допуск к льготе ДОМ.РФ:</strong> ${statusBadge(c.support_status)} <span class="hint">${esc(c.support_note)} (${esc(c.grace_years_applied ?? 0)} лет льготы → далее ${nfmt(c.post_grace_rate_pct ?? 18, 0)}%)</span></div>
        <div><strong>Налог на имущество:</strong> ${c.property_tax_federal_exempt ? "0% (фед. ОКН, пп. 3 п. 4 ст. 374 НК РФ)" : c.property_tax_holiday_years > 0 ? `льгота 0% на ${c.property_tax_holiday_years} лет (ЗСПб № 81-11)` : "2% от кадастра"} · <strong>NPV с TV при входе за 1 ₽:</strong> ${nfmt(c.best_npv_with_tv_1rub_entry_mln, 1)} млн ₽</div>
        <div><strong>Срок работ / остаток до 31.12.2030:</strong> ${esc(c.months_needed ?? "—")} мес. / ${esc(c.months_left ?? "—")} мес.</div>
      </div>
      ${warningsHtml}
    `;

    const rows = (c.all_scenarios || [])
      .map((s) => {
        const vri =
          s.land_use_match === "fits"
            ? `<span class="nir3-pill ok">ок</span>`
            : `<span class="nir3-pill warn">смена ВРИ</span>`;
        const area = s.area_fit ? "ок" : "вне коридора";
        return `<tr>
          <td><strong>${esc(s.name)}</strong></td>
          <td>${nfmt(s.score_100, 1)}</td>
          <td>${nfmt(s.rate_pct, 0)}%</td>
          <td>${nfmt(s.npv_mln, 1)}</td>
          <td>${nfmt(s.npv_with_tv_mln, 1)}</td>
          <td>+${nfmt(s.subsidy_npv_gain_mln, 1)}</td>
          <td>${nfmt(s.simple_payback_years, 1)}</td>
          <td>${vri}</td>
          <td>${area}</td>
        </tr>`;
      })
      .join("");

    $("nir3Scenarios").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Сценарий приспособления</th>
            <th>Балл</th>
            <th>Ставка</th>
            <th>NPV без TV, млн</th>
            <th>NPV с TV, млн</th>
            <th>Эффект льготы, млн</th>
            <th>Окупаем., лет</th>
            <th>ВРИ</th>
            <th>Площадь</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    `;

    if (nir3Data.urbanomy) {
      const u = nir3Data.urbanomy;
      const rec = (u.pilots_comparison || []).find((x) => x.kgiop_id === c.id);
      const port = nir3Data.spb_portfolio_summary?.neudy_156;
      const ser = u.ser_4_pilots;
      const recHtml = rec
        ? `<p class="hint"><strong>Urbanomy (ИДУ ИТМО) для объекта ${esc(c.id)} (${esc(rec.urbanomy_land_use)}, k_risk=${nfmt(rec.risk_multiplier_uncapped, 3)}):</strong>
           типовые демо-бенчмарки СПб дают NPV <strong>${nfmt(rec.urbanomy_demo.npv_mln, 1)} млн ₽</strong>,
           с реальными сметами ОКН без льгот — <strong>${nfmt(rec.urbanomy_okn_calibrated.npv_mln, 1)} млн ₽</strong>
           (НИР 3 unlevered без TV: <strong>${nfmt(rec.nir3_levered_pp175.unlevered_npv_mln, 1)} млн ₽</strong>).
           НИР 3 с кредитом ПП № 175 (5 лет льготы → 18%), налогами и TV — <strong>${nfmt(rec.nir3_levered_pp175.npv_with_tv_mln, 1)} млн ₽</strong>.</p>`
        : "";
      const portHtml = port
        ? `<p class="hint"><strong>Портфель СПб (156 неудов):</strong> пригород и периферия — ${port.by_zone.suburb_periphery} (${nfmt(port.by_zone.suburb_periphery * 100 / port.total_objects, 1)}%),
           исторический центр — ${port.by_zone.historic_center}, срединный пояс — ${port.by_zone.city_middle}.
           Оценка постоянных рабочих мест по 4 пилотам (SEREstimator): <strong>${nfmt(ser.estimated_permanent_jobs, 0)} чел.</strong></p>`
        : "";
      $("nir3Urbanomy").innerHTML = recHtml + portHtml;
    }
  }

  function syncMapOverlays() {
    if (typeof locationMap === "undefined" || !locationMap || !nir3Data) {
      setTimeout(syncMapOverlays, 300);
      return;
    }
    if (!spbLayer) spbLayer = L.layerGroup().addTo(locationMap);
    if (!routesLayer) routesLayer = L.layerGroup().addTo(locationMap);

    spbLayer.clearLayers();
    if ($("toggleSpb156").checked) {
      for (const r of nir3Data.spb_156 || []) {
        const lat = Number(r.lat),
          lon = Number(r.lon);
        if (!Number.isFinite(lat) || !Number.isFinite(lon) || r.is_pilot === "да")
          continue;
        const col = zoneColors[r.urban_zone] || "#64748b";
        L.circleMarker([lat, lon], {
          radius: 5,
          color: "#ffffff",
          weight: 1,
          fillColor: col,
          fillOpacity: 0.78,
        })
          .bindPopup(
            `<strong>${esc(r.name)}</strong><br>${esc(r.address)}<br>Район: ${esc(r.district)} · ${esc(zoneNames[r.urban_zone] || r.urban_zone)}<br>Ближайшее метро: ${esc(r.nearest_metro)} (${nfmt(r.metro_straight_km, 2)} км по прямой)`,
          )
          .addTo(spbLayer);
      }
    }

    routesLayer.clearLayers();
    if ($("toggleOsmRoutes").checked) {
      const objs = nir3Data.walkability?.objects || {};
      for (const [oid, rec] of Object.entries(objs)) {
        const rapid = rec.nearest_rapid_transit;
        if (rapid && Array.isArray(rapid.route_coords) && rapid.route_coords.length >= 2) {
          L.polyline(rapid.route_coords, {
            color: "#2b6cb0",
            weight: 3.5,
            opacity: 0.85,
          })
            .bindTooltip(
              `Пилот ${oid} → метро «${esc(rapid.name)}»: ${nfmt(rapid.minutes, 1)} мин (${nfmt(rapid.route_m, 0)} м)`,
              { sticky: true },
            )
            .addTo(routesLayer);
          L.circleMarker([rapid.lat, rapid.lon], {
            radius: 5,
            color: "#ffffff",
            weight: 1.5,
            fillColor: "#2b6cb0",
            fillOpacity: 1,
          }).addTo(routesLayer);
        }
      }
    }
  }

  async function initNir3() {
    try {
      nir3Data = await api("/api/nir3");
      if (!nir3Data || !nir3Data.cards || !nir3Data.cards.length) return;
      $("nir3Object").innerHTML = nir3Data.cards
        .map((c) => `<option value="${esc(c.id)}">${esc(c.id)} · ${esc(c.name)}</option>`)
        .join("");
      $("nir3Object").onchange = renderCard;
      $("toggleSpb156").onchange = syncMapOverlays;
      $("toggleOsmRoutes").onchange = syncMapOverlays;
      renderCard();
      syncMapOverlays();
    } catch (err) {
      console.warn("НИР 3 panel unavailable:", err);
    }
  }

  initNir3();
})();
