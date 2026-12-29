"use strict";
/* Интерактивный статический стенд НИР 3 для GitHub Pages.
 * Данные берутся из window.NIR3_SITE_DATA (scripts/build_pages.py).
 * Внешних API и формул пересчёта ИИП в браузере нет.
 */
(() => {
  const DATA = window.NIR3_SITE_DATA;
  if (!DATA) return;

  const state = {
    view: "investor",
    pilotId: DATA.pilots[0].id,
    scenarioFilter: "best", // "best" или scenario.id
    activeScenarioId: DATA.pilots[0].best_scenario_id,
    sortCol: "score_100",
    sortDir: "desc",
    cohort: "all",
    zone: "all",
    showRoutes: true,
    sensCost: "110",
    sensDisc: "20",
    sensShare: "0.7",
  };

  let map = null;
  let pointsLayer = null;
  let routesLayer = null;

  const $ = (id) => document.getElementById(id);

  const esc = (v) =>
    String(v ?? "").replace(/[&<>"']/g, (ch) => {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });

  const num = (v, d = 1) => {
    if (v === null || v === undefined || v === "" || Number.isNaN(Number(v))) return "—";
    return Number(v).toLocaleString("ru-RU", { minimumFractionDigits: d, maximumFractionDigits: d });
  };

  const sgn = (v, d = 1) => {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
    const n = Number(v);
    return `${n > 0 ? "+" : ""}${num(n, d)}`;
  };

  const ZONE_LABEL = {
    historic_center: "Исторический центр",
    city_middle: "Срединный пояс",
    suburb_periphery: "Пригород и периферия",
  };
  const ZONE_COLOR = {
    historic_center: "#c0392b",
    city_middle: "#c97a10",
    suburb_periphery: "#2b6cb0",
  };

  const ICONS = {
    check: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`,
    alert: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
    portal: `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><line x1="3" y1="10" x2="21" y2="10"/></svg>`,
    spark: `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v18"/><path d="M3 12h18"/><path d="m18.5 5.5-13 13"/><path d="m5.5 5.5 13 13"/></svg>`,
  };

  function scenarioById(id) {
    return DATA.scenarios.find((s) => s.id === id) || DATA.scenarios[0];
  }

  function pilotById(id) {
    return DATA.pilots.find((p) => p.id === id) || DATA.pilots[0];
  }

  function readHash() {
    const raw = window.location.hash.replace(/^#/, "");
    if (!raw) return;
    const p = new URLSearchParams(raw);
    if (p.get("view") === "analytics" || p.get("view") === "investor") state.view = p.get("view");
    const pid = p.get("pilot");
    if (pid && DATA.pilots.some((x) => x.id === pid)) state.pilotId = pid;
    const sc = p.get("scenario");
    if (sc === "best" || (sc && DATA.scenarios.some((x) => x.id === sc))) {
      state.scenarioFilter = sc;
      state.activeScenarioId = sc === "best" ? pilotById(state.pilotId).best_scenario_id : sc;
    }
  }

  function writeHash() {
    const p = new URLSearchParams();
    p.set("view", state.view);
    p.set("pilot", state.pilotId);
    p.set("scenario", state.scenarioFilter);
    history.replaceState(null, "", `#${p.toString()}`);
  }

  function renderMacroChips() {
    const m = DATA.meta;
    $("macroChips").innerHTML = [
      `<span class="chip">КС ЦБ <strong>${num(m.macro.cbr_key_rate_pct, 0)}%</strong></span>`,
      `<span class="chip">Рыноч. долг <strong>${num(m.macro.market_credit_rate_pct, 0)}%</strong></span>`,
      `<span class="chip">Дисконт <strong>${num(m.macro.discount_rate_pct, 0)}%</strong></span>`,
      `<span class="chip">База СМР <strong>${num(m.base_unit_cost_k_sqm, 0)} тыс. ₽/м²</strong></span>`,
      `<span class="chip">Цены нетто (без НДС ${num(m.vat_pct, 0)}%)</span>`,
    ].join("");
  }

  function renderScenarioPills() {
    const shortNames = {
      museum: "Частный музей",
      gallery: "Галерея",
      boutique_hotel: "Бутик-отель ≥ 2★",
      headquarters: "Штаб-квартира",
      gastro_event: "Ресторанный дом",
      creative_cluster: "Креативный кластер",
      education_campus: "Образование",
      wellness_retreat: "Загородный спа-отель ≥ 2★",
    };

    const bestBtn = `<button type="button" class="scenario-pill ${state.scenarioFilter === "best" ? "is-active" : ""}" data-sc="best">Лучший для объекта</button>`;
    const btns = DATA.scenarios
      .map(
        (sc) =>
          `<button type="button" class="scenario-pill ${state.scenarioFilter === sc.id ? "is-active" : ""}" data-sc="${esc(sc.id)}">
            <span>${esc(shortNames[sc.id] || sc.name)}</span>
            <span class="pill-rate">${num(sc.loan_rate_pct, 0)}%</span>
          </button>`,
      )
      .join("");

    $("scenarioPills").innerHTML = bestBtn + btns;
    const activeSc = scenarioById(state.activeScenarioId);
    $("scenarioMotiveHint").textContent =
      state.scenarioFilter === "best"
        ? "Для каждого памятника показан сценарий с максимальным интегральным баллом 0–100."
        : activeSc.motive;

    $("scenarioPills")
      .querySelectorAll(".scenario-pill")
      .forEach((btn) => {
        btn.addEventListener("click", () => {
          const val = btn.dataset.sc;
          state.scenarioFilter = val;
          state.activeScenarioId = val === "best" ? pilotById(state.pilotId).best_scenario_id : val;
          writeHash();
          renderInvestorView();
        });
      });
  }

  function realizationBadge(status) {
    if (status === "Инвестор найден") return `<span class="badge badge-lavender">Инвестор найден</span>`;
    if (status === "Решение отсутствует") return `<span class="badge badge-amber">Решение отсутствует</span>`;
    return `<span class="badge badge-neutral">${esc(status || "—")}</span>`;
  }

  function renderPilotGrid() {
    const scored = DATA.pilots
      .map((p) => {
        const scId = state.scenarioFilter === "best" ? p.best_scenario_id : state.scenarioFilter;
        return { p, scId, ev: p.evaluations[scId] };
      })
      .sort((a, b) => b.ev.score_100 - a.ev.score_100);

    $("pilotRankCaption").textContent =
      state.scenarioFilter === "best"
        ? "Каждый объект показан в своём лучшем сценарии"
        : `Ранжирование под сценарий «${scenarioById(state.scenarioFilter).name}»`;

    $("pilotGrid").innerHTML = scored
      .map(({ p, scId, ev }) => {
        const sc = scenarioById(scId);
        return `
          <button type="button" class="pilot-card ${p.id === state.pilotId ? "is-active" : ""}" data-pid="${esc(p.id)}">
            <div class="pilot-thumb-wrap">
              <img class="pilot-thumb" src="${esc(p.photo)}" alt="${esc(p.name)}" />
              <span class="pilot-score-float">${num(ev.score_100, 1)}</span>
            </div>
            <div class="pilot-card-body">
              <div class="pilot-card-title">${esc(p.name)}</div>
              <div class="pilot-card-meta">${esc(p.district)} · ${num(p.area_sqm, 0)} м² · КГИОП ${esc(p.id)}</div>
              <div class="pilot-card-meta">${esc(sc.name)}</div>
              <div class="pilot-card-foot">
                <span>${ev.capex_low_mln}–${ev.capex_high_mln} млн ₽</span>
                ${realizationBadge(p.market_2026.realization_status)}
              </div>
            </div>
          </button>`;
      })
      .join("");

    $("pilotGrid")
      .querySelectorAll(".pilot-card")
      .forEach((card) => {
        card.addEventListener("click", () => {
          state.pilotId = card.dataset.pid;
          if (state.scenarioFilter === "best") {
            state.activeScenarioId = pilotById(state.pilotId).best_scenario_id;
          }
          writeHash();
          renderInvestorView();
        });
      });
  }

  function renderObjectWorkspace() {
    const p = pilotById(state.pilotId);
    const sc = scenarioById(state.activeScenarioId);
    const ev = p.evaluations[sc.id];
    const m = p.market_2026;
    const w = p.walkability;

    const taxText = ev.prop_tax_fed_exempt
      ? "0% (федеральный ОКН, пп. 3 п. 4 ст. 374 НК РФ)"
      : p.area_sqm <= 500
        ? "2,2% от остаточ. стоимости (≤ 500 м², ЗСПб № 684-96)"
        : ev.prop_tax_holiday_yrs > 0
          ? `0% на ${ev.prop_tax_holiday_yrs} лет (ЗСПб № 81-11)`
          : "2,0% от кадастра (ЗСПб № 684-96; окно 3 л. превышено)";

    const deadlineBadge = p.eligibility.fits_deadline_2030
      ? `<span class="badge badge-lime">Цикл ≤ 31.12.2030 (${p.eligibility.months_needed} / ${p.eligibility.months_left} мес.)</span>`
      : `<span class="badge badge-rose">Цикл > 31.12.2030 (${p.eligibility.months_needed} / ${p.eligibility.months_left} мес.)</span>`;

    const auctionText = m.auction_form
      ? `<strong>Факт торгов на наследие.дом.рф (29.12.2026):</strong> ${esc(m.auction_form)} от ${esc(m.auction_date || "—")} (${esc(m.auction_status || "—")}), нач. цена <strong>${m.start_price_rub ? `${num(m.start_price_rub / 1e6, 2)} млн ₽` : "—"}</strong>, роль инвестора: ${esc(m.investor_role || "—")}, этап: ${esc(m.restoration_status || "—")}.`
      : `<strong>Статус на наследие.дом.рф (29.12.2026):</strong> ${esc(m.portal_status)} · ${esc(m.realization_status)} (торги ещё не объявлены).`;

    const factorsHtml = DATA.groups
      .map((g) => {
        const val = (ev.groups[g.id] ?? 0) * 100;
        const wt = (sc.weights[g.id] ?? 0) * 100;
        const fillCls = val >= 68 ? "is-lime" : val < 40 ? "is-amber" : "";
        return `
          <div class="factor-row">
            <div class="factor-top">
              <span>${esc(g.short)} <span class="muted">(вес ${num(wt, 0)}%)</span></span>
              <strong>${num(val, 1)} / 100</strong>
            </div>
            <div class="bar-track" role="progressbar" aria-valuenow="${Math.round(val)}" aria-valuemin="0" aria-valuemax="100" aria-label="${esc(g.short)}">
              <div class="bar-fill ${fillCls}" style="width:${Math.max(2, Math.min(100, val)).toFixed(1)}%"></div>
            </div>
          </div>`;
      })
      .join("");

    const notesItems = [];
    if (ev.notes && ev.notes.length) {
      ev.notes.forEach((n) => notesItems.push(`<li>${ICONS.alert}<span>${esc(n)}</span></li>`));
    } else {
      notesItems.push(`<li>${ICONS.check}<span>Критических ограничений по площади, ВРИ и срокам не выявлено.</span></li>`);
    }
    if (!ev.prop_tax_fed_exempt && p.area_sqm > 500 && p.eligibility.months_needed > 36) {
      notesItems.push(`<li>${ICONS.alert}<span>Региональная льгота ЗСПб № 81-11 не включена в базу: срок работ превышает 3 календарных года.</span></li>`);
    }

    $("objectWorkspace").innerHTML = `
      <div class="ws-hero">
        <div class="ws-photo-col">
          <div class="ws-photo-frame">
            <img src="${esc(p.photo)}" alt="${esc(p.name)}" />
          </div>
          <div class="ws-photo-cap">Фото: платформа «Наследие» ДОМ.РФ (подробнее — <a href="photo-sources.md">источники</a>)</div>
        </div>
        <div class="ws-info-col">
          <div class="ws-title-row">
            <h2>${esc(p.name)}</h2>
            <div class="ws-badges">
              ${realizationBadge(m.realization_status)}
              ${m.program_1000_okn === "Да" ? `<span class="badge badge-lime">Программа 1000 ОКН</span>` : ""}
              ${deadlineBadge}
            </div>
          </div>
          <p class="muted">${esc(p.address)} · ${esc(p.district)} район · ${esc(ZONE_LABEL[p.urban_zone] || p.urban_zone)}</p>
          <dl class="ws-facts">
            <div class="fact-item"><dt>ЕГРОКН / КГИОП</dt><dd>${esc(p.egrokn)} / ${esc(p.id)}</dd></div>
            <div class="fact-item"><dt>Площадь здания / ЗУ</dt><dd>${num(p.area_sqm, 1)} м² / ${num(p.site_area_sqm, 0)} м²</dd></div>
            <div class="fact-item"><dt>Категория охраны</dt><dd>${esc(p.category)}</dd></div>
            <div class="fact-item"><dt>Критерии ст. 50.1 73-ФЗ</dt><dd>${esc(p.criteria_confirmed)} из 6 (АТС/акт ${esc(p.latest_doc_date)})</dd></div>
            <div class="fact-item"><dt>Пешком до рельс. узла (OSM)</dt><dd>${num(w.minutes, 1)} мин · ${esc(w.station)}</dd></div>
            <div class="fact-item"><dt>ВРИ участка</dt><dd>${ev.land_use_match === "fits" ? "совпадает со сценарием" : "требует уточнения / смены"}</dd></div>
          </dl>
          <div class="ws-auction-line">${auctionText}</div>
        </div>
      </div>

      <div class="metrics-band">
        <div class="metric-cell">
          <span class="metric-label">ИИП ОКН · ${esc(sc.name)}</span>
          <span class="metric-value">${num(ev.score_100, 1)} / 100</span>
          <span class="metric-sub">k_risk (физич.): ${num(ev.risk_mult_phys, 3)}</span>
        </div>
        <div class="metric-cell">
          <span class="metric-label">Вилка реставрации (СМР)</span>
          <span class="metric-value">${ev.capex_low_mln}–${ev.capex_high_mln} млн ₽</span>
          <span class="metric-sub">${num(ev.capex_k_sqm, 0)} тыс. ₽/м² · лимит кредита ${num(p.eligibility.loan_limit_mln, 0)} млн ₽</span>
        </div>
        <div class="metric-cell">
          <span class="metric-label">Кредит (Правила № 24-67441-01986-Р)</span>
          <span class="metric-value">${num(ev.loan_rate_pct, 0)}% → ${num(ev.post_grace_rate_pct, 0)}%</span>
          <span class="metric-sub pos">Льгота в экспл.: ${esc(ev.grace_years_op)} г. · выигрыш ${sgn(ev.subsidy_gain_mln, 1)} млн ₽</span>
        </div>
        <div class="metric-cell">
          <span class="metric-label">NPV с TV (15 л., дисконт 20%)</span>
          <span class="metric-value">${num(ev.npv_tv_mln, 1)} млн ₽</span>
          <span class="metric-sub ${ev.npv_tv_1rub_mln >= 0 ? "pos" : "neg"}">Вход 1 ₽: ${num(ev.npv_tv_1rub_mln, 1)} млн ₽ · min DSCR ${num(ev.min_dscr, 2)}</span>
        </div>
      </div>

      <div class="ws-body-grid">
        <div class="ws-breakdown">
          <h3>Вклад 5 групп факторов в оценку сценария</h3>
          <p class="muted">${esc(sc.motive)}</p>
          <div class="factor-list">${factorsHtml}</div>
        </div>
        <div class="ws-notes">
          <div>
            <h3>Экономика и налоговый режим</h3>
            <dl class="finance-dl">
              <dt>Выручка / OPEX (год 1, нетто)</dt><dd>${num(ev.rev_mln, 1)} / ${num(ev.opex_mln, 1)} млн ₽</dd>
              <dt>NOI до налога на имущество</dt><dd>${num(ev.noi_mln, 1)} млн ₽</dd>
              <dt>Налог на имущество</dt><dd>${esc(taxText)}</dd>
              <dt>Сумма кредита / собств. капитал</dt><dd>${num(ev.loan_mln, 1)} / ${num(ev.equity_mln, 1)} млн ₽</dd>
              <dt>Терминальная стоимость (cap ${num(ev.exit_cap_pct, 1)}%)</dt><dd>${num(ev.tv_mln, 1)} млн ₽</dd>
              <dt>Простая окупаемость / IRR с TV</dt><dd>${ev.pp_years ? `${num(ev.pp_years, 1)} лет` : "> 15 лет"} / ${ev.irr_tv_pct !== null ? `${num(ev.irr_tv_pct, 1)}%` : "—"}</dd>
            </dl>
          </div>
          <div>
            <h3>Ограничения и условия допуска</h3>
            <ul class="note-list">${notesItems.join("")}</ul>
          </div>
        </div>
      </div>
    `;
  }

  function renderPortalCompare() {
    const d3 = DATA.portfolio_evolution.domrf_nir3_2026;
    const prefYes = d3.by_preferential_credit?.["Да"] ?? 0;
    const srocInv = d3.fields_completeness?.["Макс. срок разработки ПД (блок Инвестор)"]?.filled ?? 0;
    const finPrice = d3.fields_completeness?.["Итоговая цена торгов"]?.filled ?? 0;
    const propUse = d3.documents_completeness?.["Предложение по современному использованию"]?.filled ?? 0;
    const bti = d3.documents_completeness?.["Технический план БТИ"]?.filled ?? 0;
    const kNew = DATA.portfolio_evolution.kgiop_nir3_2026.new_template_columns_audit;

    $("portalCompare").innerHTML = `
      <div class="compare-col">
        <h3>${ICONS.portal}<span>Текущая карточка наследие.дом.рф (срез 29.12.2026)</span></h3>
        <ul class="compare-list">
          <li><span>Паспорт объекта (лист «Документы»)</span><span class="compare-val">173 / 198 (87,4%)</span></li>
          <li><span>Макс. сроки ПД и работ (блок «Инвестор»)</span><span class="compare-val">${srocInv} / 198 (48,5%)</span></li>
          <li><span>Итоговая цена состоявшихся торгов</span><span class="compare-val is-gap">${finPrice} / 198 (9,1%)</span></li>
          <li><span>Объектов с флагом льготного кредита</span><span class="compare-val is-gap">${prefYes} / 198 (1,0%)</span></li>
          <li><span>Предложение по современному использованию</span><span class="compare-val is-gap">${propUse} / 198 (0,0%)</span></li>
          <li><span>Технический план БТИ</span><span class="compare-val is-gap">${bti} / 198 (0,0%)</span></li>
          <li><span>Новые аналитич. колонки КГИОП (${kNew.checked} шт.)</span><span class="compare-val is-gap">0 / 173 (0,0%)</span></li>
        </ul>
      </div>
      <div class="compare-col is-proposed">
        <h3>${ICONS.spark}<span>Предлагаемая вкладка ИИП ОКН (НИР 3)</span></h3>
        <ul class="compare-list">
          <li><span>Человекочитаемый балл под цель инвестора</span><span class="compare-val is-ok">0–100 по 8 сценариям</span></li>
          <li><span>Вилка СМР с калибровкой по 12 сметам СПб</span><span class="compare-val is-ok">IQR 211–358 тыс. ₽/м²</span></li>
          <li><span>Двухступенчатый кредит (с даты выдачи)</span><span class="compare-val is-ok">6% / 9% → 18%</span></li>
          <li><span>Разделение статуса (ПП № 175) и субсидии</span><span class="compare-val is-ok">проверка 31.12.2030</span></li>
          <li><span>Налоги РФ и СПб (374 НК, 283 НК, 81-11, 684-96)</span><span class="compare-val is-ok">автоматически</span></li>
          <li><span>Пешая доступность по графу OSM (4 из 4)</span><span class="compare-val is-ok">точные маршруты</span></li>
          <li><span>Оценка при входе за 1 ₽ и стресс-тест</span><span class="compare-val is-ok">108 кейсов</span></li>
        </ul>
      </div>
    `;
  }

  function renderScenarioTable() {
    const p = pilotById(state.pilotId);
    const rows = DATA.scenarios.map((sc) => {
      const ev = p.evaluations[sc.id];
      return {
        id: sc.id,
        name: sc.name,
        score_100: ev.score_100,
        loan_rate_pct: ev.loan_rate_pct,
        capex_mln: ev.capex_mln,
        npv_tv_mln: ev.npv_tv_mln,
        npv_tv_1rub_mln: ev.npv_tv_1rub_mln,
        subsidy_gain_mln: ev.subsidy_gain_mln,
        pp_years: ev.pp_years ?? 999,
        pp_label: ev.pp_years ? num(ev.pp_years, 1) : "> 15",
        land_use_match: ev.land_use_match,
        area_fit: ev.area_fit,
      };
    });

    rows.sort((a, b) => {
      const col = state.sortCol;
      const av = a[col];
      const bv = b[col];
      const cmp = typeof av === "string" ? av.localeCompare(bv, "ru") : av - bv;
      return state.sortDir === "asc" ? cmp : -cmp;
    });

    const arrow = (col) => (state.sortCol === col ? (state.sortDir === "asc" ? " ↑" : " ↓") : "");

    $("scenarioTableWrap").innerHTML = `
      <table>
        <thead>
          <tr>
            <th class="sortable" data-col="name">Сценарий приспособления${arrow("name")}</th>
            <th class="sortable num" data-col="score_100">Балл${arrow("score_100")}</th>
            <th class="sortable num" data-col="loan_rate_pct">Ставка${arrow("loan_rate_pct")}</th>
            <th class="sortable num" data-col="capex_mln">СМР, млн ₽${arrow("capex_mln")}</th>
            <th class="sortable num" data-col="npv_tv_mln">NPV с TV${arrow("npv_tv_mln")}</th>
            <th class="sortable num" data-col="npv_tv_1rub_mln">Вход 1 ₽${arrow("npv_tv_1rub_mln")}</th>
            <th class="sortable num" data-col="subsidy_gain_mln">Льгота, млн${arrow("subsidy_gain_mln")}</th>
            <th class="sortable num" data-col="pp_years">Окуп., лет${arrow("pp_years")}</th>
            <th>ВРИ / площадь</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map(
              (r) => `
              <tr class="clickable-row ${r.id === state.activeScenarioId ? "is-selected" : ""}" data-sc="${esc(r.id)}">
                <td><strong>${esc(r.name)}</strong></td>
                <td class="num">
                  <span class="score-inline">
                    <span class="score-inline-track"><span class="score-inline-fill" style="width:${Math.max(4, r.score_100)}%;background:${r.score_100 >= 65 ? "#69a523" : "#112832"}"></span></span>
                    <strong>${num(r.score_100, 1)}</strong>
                  </span>
                </td>
                <td class="num">${num(r.loan_rate_pct, 0)}%</td>
                <td class="num">${num(r.capex_mln, 0)}</td>
                <td class="num">${num(r.npv_tv_mln, 1)}</td>
                <td class="num">${num(r.npv_tv_1rub_mln, 1)}</td>
                <td class="num">${sgn(r.subsidy_gain_mln, 1)}</td>
                <td class="num">${esc(r.pp_label)}</td>
                <td>${r.land_use_match === "fits" ? `<span class="badge badge-lime">ВРИ ок</span>` : `<span class="badge badge-amber">смена ВРИ</span>`} ${r.area_fit ? "" : `<span class="badge badge-neutral">вне корид.</span>`}</td>
              </tr>`,
            )
            .join("")}
        </tbody>
      </table>
    `;

    $("scenarioTableWrap")
      .querySelectorAll("th.sortable")
      .forEach((th) => {
        th.addEventListener("click", () => {
          const col = th.dataset.col;
          if (state.sortCol === col) {
            state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
          } else {
            state.sortCol = col;
            state.sortDir = col === "name" ? "asc" : "desc";
          }
          renderScenarioTable();
        });
      });

    $("scenarioTableWrap")
      .querySelectorAll("tr.clickable-row")
      .forEach((tr) => {
        tr.addEventListener("click", () => {
          state.activeScenarioId = tr.dataset.sc;
          state.scenarioFilter = tr.dataset.sc;
          writeHash();
          renderInvestorView();
        });
      });
  }

  function renderInvestorView() {
    renderScenarioPills();
    renderPilotGrid();
    renderObjectWorkspace();
    renderPortalCompare();
    renderScenarioTable();
  }

  /* ================= РЕЖИМ 2: АНАЛИТИКА И КАРТА ================= */

  function renderAnalyticsKpis() {
    const kc = DATA.portfolio_evolution.kgiop_continuity;
    const d2 = DATA.portfolio_evolution.domrf_nir2;
    const d3 = DATA.portfolio_evolution.domrf_nir3_2026;
    const prefYes = d3.by_preferential_credit?.["Да"] ?? 0;
    const farCount = DATA.spb_points.filter((pt) => pt.m_km !== null && pt.m_km > 3.0).length;
    const farPct = (farCount * 100) / DATA.spb_points.length;

    $("analyticsKpis").innerHTML = `
      <div class="kpi-card">
        <span class="metric-label">Реестр неудов КГИОП</span>
        <span class="kpi-num">${kc.nir2_total} → ${kc.nir3_2026_total}</span>
        <span class="metric-sub">${kc.common_count} общих (${num(kc.retention_pct, 1)}%), +${kc.added_count} / −${kc.removed_count}</span>
      </div>
      <div class="kpi-card">
        <span class="metric-label">Витрина наследие.дом.рф</span>
        <span class="kpi-num">${d2.total} → ${d3.total}</span>
        <span class="metric-sub">Инвестор найден: ${d2.investor_found} → ${d3.by_realization_status?.["Инвестор найден"] ?? 0}</span>
      </div>
      <div class="kpi-card">
        <span class="metric-label">Льготное кредитование (факт)</span>
        <span class="kpi-num">${prefYes} из ${d3.total}</span>
        <span class="metric-sub">1,0% объектов СПб на витрине</span>
      </div>
      <div class="kpi-card">
        <span class="metric-label">Вне пешей зоны метро (&gt; 3 км)</span>
        <span class="kpi-num">${farCount} из ${DATA.spb_points.length}</span>
        <span class="metric-sub">${num(farPct, 1)}% портфеля в пригородах / периферии</span>
      </div>
    `;
  }

  function ensureMap() {
    if (map || typeof L === "undefined") return;
    map = L.map("spbMap", { scrollWheelZoom: false }).setView([59.95, 30.22], 10);
    L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
      { maxZoom: 18, attribution: "© Esri, OpenStreetMap" },
    ).addTo(map);
    pointsLayer = L.layerGroup().addTo(map);
    routesLayer = L.layerGroup().addTo(map);
    renderMapLayers();
  }

  function renderMapLayers() {
    if (!map || !pointsLayer || !routesLayer) return;
    pointsLayer.clearLayers();
    routesLayer.clearLayers();

    const boundsPts = [];
    for (const pt of DATA.spb_points) {
      const isNew = String(pt.cohort || "").includes("новый");
      if (state.cohort === "common" && isNew) continue;
      if (state.cohort === "new" && !isNew) continue;
      if (state.zone !== "all" && pt.zone !== state.zone) continue;

      if (pt.pilot) continue;
      boundsPts.push([pt.lat, pt.lon]);
      L.circleMarker([pt.lat, pt.lon], {
        radius: isNew ? 6.5 : 5,
        color: isNew ? "#112832" : "#ffffff",
        weight: isNew ? 1.8 : 1,
        fillColor: isNew ? "#10b981" : ZONE_COLOR[pt.zone] || "#64748b",
        fillOpacity: isNew ? 0.94 : 0.8,
      })
        .bindPopup(
          `<strong>${esc(pt.name)}</strong><br>${esc(pt.addr)}<br>Район: ${esc(pt.dist)} · ${esc(ZONE_LABEL[pt.zone] || pt.zone)}<br>Срез: ${esc(pt.cohort)}<br>Ближайшее метро: ${esc(pt.metro)} (${num(pt.m_km, 2)} км по прямой)`,
        )
        .addTo(pointsLayer);
    }

    // 4 пилотных объекта поверх остальных
    for (const p of DATA.pilots) {
      if (!p.lat || !p.lon) continue;
      if (state.zone !== "all" && p.urban_zone !== state.zone) continue;
      if (state.cohort === "new") continue;
      boundsPts.push([p.lat, p.lon]);
      const ev = p.evaluations[p.best_scenario_id];
      const marker = L.circleMarker([p.lat, p.lon], {
        radius: 9,
        color: "#1c1b28",
        weight: 2.2,
        fillColor: "#f59e0b",
        fillOpacity: 1,
      }).addTo(pointsLayer);

      const popupDiv = document.createElement("div");
      popupDiv.innerHTML = `<strong>Пилот ${esc(p.id)}: ${esc(p.name)}</strong><br>${esc(p.district)} · ${num(p.area_sqm, 0)} м²<br>Лучший балл: <strong>${num(ev.score_100, 1)}</strong> · ${esc(p.walkability.station)} (${num(p.walkability.minutes, 1)} мин)`;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "popup-btn";
      btn.textContent = "Открыть карточку";
      btn.addEventListener("click", () => {
        state.pilotId = p.id;
        state.scenarioFilter = "best";
        state.activeScenarioId = p.best_scenario_id;
        setView("investor");
      });
      popupDiv.appendChild(document.createElement("br"));
      popupDiv.appendChild(btn);
      marker.bindPopup(popupDiv);

      if (state.showRoutes && p.walkability.route_coords?.length >= 2) {
        L.polyline(p.walkability.route_coords, {
          color: "#2b6cb0",
          weight: 3.5,
          opacity: 0.85,
        })
          .bindTooltip(`${esc(p.id)} → ${esc(p.walkability.station)}: ${num(p.walkability.minutes, 1)} мин (${num(p.walkability.route_m, 0)} м)`, { sticky: true })
          .addTo(routesLayer);
        if (p.walkability.station_lat && p.walkability.station_lon) {
          L.circleMarker([p.walkability.station_lat, p.walkability.station_lon], {
            radius: 4.5,
            color: "#ffffff",
            weight: 1.5,
            fillColor: "#2b6cb0",
            fillOpacity: 1,
          }).addTo(routesLayer);
        }
      }
    }

    if (boundsPts.length >= 2) {
      map.fitBounds(boundsPts, { padding: [26, 26], maxZoom: 12 });
    }
  }

  function renderDistrictAndCompletenessCharts() {
    const top10 = DATA.portfolio_evolution.district_evolution.slice(0, 10);
    const maxD = Math.max(...top10.map((x) => x.nir3_2026_count));
    $("districtChart").innerHTML = top10
      .map((d) => {
        const w = (d.nir3_2026_count * 100) / maxD;
        const deltaTxt = d.delta !== 0 ? ` (${d.delta > 0 ? "+" : ""}${d.delta})` : "";
        const cls = d.district === "Центральный" ? "is-coral" : d.district === "Выборгский" || d.district === "Калининский" ? "is-amber" : "is-blue";
        return `
          <div class="hbar-row">
            <span class="hbar-label" title="${esc(d.district)}">${esc(d.district)}</span>
            <div class="hbar-track"><div class="hbar-fill ${cls}" style="width:${w.toFixed(1)}%"></div></div>
            <span class="hbar-val">${d.nir3_2026_count}${deltaTxt}</span>
          </div>`;
      })
      .join("");

    const d3 = DATA.portfolio_evolution.domrf_nir3_2026;
    const gaps = [
      { label: "Утв. границы территории", pct: d3.documents_completeness["Утверждение границ территории"]?.pct ?? 0, text: "196 / 198", cls: "is-lime" },
      { label: "Паспорт объекта (ДОМ.РФ)", pct: d3.documents_completeness["Паспорт объекта"]?.pct ?? 0, text: "173 / 198", cls: "is-lime" },
      { label: "Макс. сроки (блок Инвестор)", pct: d3.fields_completeness["Макс. срок разработки ПД (блок Инвестор)"]?.pct ?? 0, text: "96 / 198", cls: "is-amber" },
      { label: "Итоговая цена торгов", pct: d3.fields_completeness["Итоговая цена торгов"]?.pct ?? 0, text: "18 / 198", cls: "is-coral" },
      { label: "Льготный кредит (факт)", pct: 1.0, text: "2 / 198", cls: "is-coral" },
      { label: "Предложение использования", pct: 0, text: "0 / 198", cls: "is-muted" },
      { label: "Новые колонки КГИОП (54)", pct: 0, text: "0 / 173", cls: "is-muted" },
    ];
    $("completenessChart").innerHTML = gaps
      .map(
        (g) => `
          <div class="hbar-row">
            <span class="hbar-label" title="${esc(g.label)}">${esc(g.label)}</span>
            <div class="hbar-track"><div class="hbar-fill ${g.cls}" style="width:${Math.max(g.pct > 0 ? 1.5 : 0, g.pct).toFixed(1)}%"></div></div>
            <span class="hbar-val">${esc(g.text)}</span>
          </div>`,
      )
      .join("");
  }

  function renderThresholdChart() {
    // Ставим "2 крит. (в перечне)" сразу после "2 крит.", чтобы бары шли строго монотонно
    const raw = DATA.threshold.slice();
    const orderKey = (r) => {
      if (r.has_critical) return 99;
      if (r.in_interagency_list) return 2.5;
      return r.criteria_confirmed;
    };
    const rows = raw.sort((a, b) => orderKey(a) - orderKey(b));
    const W = 540, H = 220, padL = 42, padR = 16, padT = 22, padB = 46;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const maxGain = Math.max(...rows.map((r) => r.npv_gain_from_subsidy_mln), 1) * 1.18;
    const step = plotW / rows.length;
    const barW = step * 0.58;

    const bars = rows
      .map((r, i) => {
        const x = padL + i * step + (step - barW) / 2;
        const h = (r.npv_gain_from_subsidy_mln / maxGain) * plotH;
        const y = padT + plotH - h;
        const fill = r.eligible ? "#69a523" : "#c8ceda";
        const lbl = r.case.replace("крит. ", "").replace("(в перечне)", "+МВРГ").replace("критич. 7–9", "пп. 7–9");
        return `
          <g>
            <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(2, h).toFixed(1)}" rx="4" fill="${fill}" />
            <text x="${(x + barW / 2).toFixed(1)}" y="${(y - 5).toFixed(1)}" text-anchor="middle" font-size="10.5" font-weight="600" fill="${r.eligible ? "#365f11" : "#565b6c"}">${r.npv_gain_from_subsidy_mln > 0 ? `+${num(r.npv_gain_from_subsidy_mln, 1)}` : "0"}</text>
            <text x="${(x + barW / 2).toFixed(1)}" y="${H - 22}" text-anchor="middle" font-size="9.5" fill="#565b6c">${esc(lbl)}</text>
            <text x="${(x + barW / 2).toFixed(1)}" y="${H - 9}" text-anchor="middle" font-size="8.5" fill="#7a8094">${num(r.score_100, 0)} б.</text>
          </g>`;
      })
      .join("");

    const cutX = padL + 3 * step;
    $("thresholdChart").innerHTML = `
      <svg class="svg-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Пороговый выигрыш льготного кредита по критериям ст. 50.1 73-ФЗ">
        <line x1="${padL}" y1="${padT + plotH}" x2="${W - padR}" y2="${padT + plotH}" stroke="#c8ceda" stroke-width="1"/>
        <line x1="${cutX.toFixed(1)}" y1="${padT}" x2="${cutX.toFixed(1)}" y2="${padT + plotH}" stroke="#c0392b" stroke-width="1.3" stroke-dasharray="4 3"/>
        <text x="${(cutX + 5).toFixed(1)}" y="${padT + 10}" font-size="9.5" font-weight="600" fill="#8c2323">порог льготы</text>
        ${bars}
        <text x="12" y="${padT + plotH / 2}" transform="rotate(-90 12 ${padT + plotH / 2})" text-anchor="middle" font-size="10" fill="#565b6c">Выигрыш NPV, млн ₽</text>
      </svg>
      <div class="chart-caption-row">
        <span>Под столбцами — интегральный балл (0–100) с согласованным флагом аварийности.</span>
      </div>
    `;
  }

  function renderProcurementChart() {
    const items = DATA.procurement.items;
    const sum = DATA.procurement.summary;
    const [pMin, pMax] = DATA.procurement.pilot_capex_k_range;
    const maxV = 540;
    const pct = (v) => `${Math.max(0, Math.min(100, (v * 100) / maxV)).toFixed(1)}%`;

    $("procurementChart").innerHTML = `
      <div class="hbar-chart">
        ${items
          .map((it) => {
            const cls =
              it.status_group === "completed"
                ? "is-lime"
                : it.status_group === "planned_megaproject"
                  ? "is-muted"
                  : it.status_group === "domrf_loan"
                    ? "is-blue"
                    : "is-amber";
            return `
              <div class="hbar-row">
                <span class="hbar-label" title="${esc(it.name)} (${esc(it.status)})">${esc(it.name)}</span>
                <div class="hbar-track">
                  <div class="iqr-band" style="left:${pct(sum.realized_q1_thousand_rub)};width:${pct(sum.realized_q3_thousand_rub - sum.realized_q1_thousand_rub)}"></div>
                  <div class="pilot-band" style="left:${pct(pMin)};width:${pct(pMax - pMin)}"></div>
                  <div class="hbar-fill ${cls}" style="width:${pct(it.cost_2026_k_sqm)}"></div>
                  <div class="median-line" style="left:${pct(sum.realized_median_thousand_rub)}"></div>
                </div>
                <span class="hbar-val">${num(it.cost_2026_k_sqm, 0)} тыс.</span>
              </div>`;
          })
          .join("")}
      </div>
      <div class="chart-caption-row">
        <span>Синяя линия — медиана <strong>${num(sum.realized_median_thousand_rub, 1)} тыс. ₽/м²</strong></span>
        <span>Синий фон — IQR ${num(sum.realized_q1_thousand_rub, 0)}–${num(sum.realized_q3_thousand_rub, 0)}</span>
        <span>Пунктир — пилоты v2.2 (<strong>${num(pMin, 0)}–${num(pMax, 0)} тыс. ₽/м²</strong>)</span>
      </div>
    `;
  }

  function renderSensitivityTable() {
    const bc = Number(state.sensCost);
    const dc = Number(state.sensDisc);
    const sh = Number(state.sensShare);
    const filtered = DATA.sensitivity.filter(
      (r) => Math.abs(r.base_k - bc) < 0.1 && Math.abs(r.disc_pct - dc) < 0.1 && Math.abs(r.credit_share - sh) < 0.01,
    );

    $("sensitivityTable").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Пилотный объект</th>
            <th>Целевой сценарий теста</th>
            <th class="num">СМР, млн ₽</th>
            <th class="num">NPV без TV, млн ₽</th>
            <th class="num">NPV с TV, млн ₽</th>
            <th class="num">IRR с TV</th>
            <th class="num">Окупаемость, лет</th>
          </tr>
        </thead>
        <tbody>
          ${filtered
            .map(
              (r) => `
              <tr>
                <td><strong>${esc(r.id)} · ${esc(r.name)}</strong></td>
                <td>${esc(r.sc_name)}</td>
                <td class="num">${num(r.capex_mln, 1)}</td>
                <td class="num">${num(r.npv_mln, 1)}</td>
                <td class="num"><strong>${num(r.npv_tv_mln, 1)}</strong></td>
                <td class="num">${r.irr_tv_pct !== null ? `${num(r.irr_tv_pct, 2)}%` : "—"}</td>
                <td class="num">${r.pp_years !== null ? num(r.pp_years, 1) : "> 15"}</td>
              </tr>`,
            )
            .join("")}
        </tbody>
      </table>
    `;
  }

  function renderUrbanomyTable() {
    const u = DATA.urbanomy;
    if (!u) {
      $("urbanomyTable").innerHTML = `<p class="muted">Сводка внешней библиотеки Urbanomy отсутствует в данном бандле.</p>`;
      return;
    }
    const ser = u.ser_4_pilots || {};
    const jmap = ser.jobs_by_pilot || {};
    $("urbanomyTable").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Пилот (класс)</th>
            <th class="num">k_risk физич.</th>
            <th class="num">Демо Urbanomy (unlev.)</th>
            <th class="num">ОКН-Urbanomy (unlev.)</th>
            <th class="num">НИР 3 unlevered</th>
            <th class="num">Расхожд. unlev.</th>
            <th class="num">НИР 3 lev. с TV</th>
            <th class="num">Мест (18 м²/чел.)</th>
          </tr>
        </thead>
        <tbody>
          ${u.pilots_comparison
            .map((r) => {
              const uo = r.urbanomy_okn_calibrated.npv_mln;
              const nu = r.nir3_levered_pp175.unlevered_npv_mln;
              const diff = (Math.abs(uo - nu) / Math.abs(uo)) * 100;
              return `
                <tr>
                  <td><strong>${esc(r.kgiop_id)}</strong> (${esc(r.urbanomy_land_use)})</td>
                  <td class="num">${num(r.risk_multiplier_uncapped, 3)}</td>
                  <td class="num">${sgn(r.urbanomy_demo.npv_mln, 1)}</td>
                  <td class="num">${num(uo, 1)}</td>
                  <td class="num">${num(nu, 1)}</td>
                  <td class="num">${num(diff, 1)}%</td>
                  <td class="num"><strong>${num(r.nir3_levered_pp175.npv_with_tv_mln, 1)}</strong></td>
                  <td class="num">${num(jmap[r.kgiop_id] ?? 0, 0)}</td>
                </tr>`;
            })
            .join("")}
        </tbody>
      </table>
      <p class="muted" style="margin-top:10px">
        Итого по 4 пилотам (SEREstimator, Петростат 2025 г.): вложения <strong>${num(ser.total_investment_need_mln, 1)} млн ₽</strong>, оценка постоянных рабочих мест <strong>${num(ser.estimated_permanent_jobs, 0)} чел.</strong> (верхняя граница по офисной норме).
      </p>
    `;
  }

  function renderAnalyticsOnce() {
    renderAnalyticsKpis();
    renderDistrictAndCompletenessCharts();
    renderThresholdChart();
    renderProcurementChart();
    renderSensitivityTable();
    renderUrbanomyTable();
  }

  function setView(view) {
    state.view = view;
    const isInv = view === "investor";
    $("viewInvestor").hidden = !isInv;
    $("viewAnalytics").hidden = isInv;
    $("tabInvestor").classList.toggle("is-active", isInv);
    $("tabInvestor").setAttribute("aria-selected", String(isInv));
    $("tabAnalytics").classList.toggle("is-active", !isInv);
    $("tabAnalytics").setAttribute("aria-selected", String(!isInv));
    writeHash();
    if (!isInv) {
      ensureMap();
      setTimeout(() => map && map.invalidateSize(), 60);
    } else {
      renderInvestorView();
    }
  }

  function init() {
    readHash();
    renderMacroChips();
    renderInvestorView();
    renderAnalyticsOnce();

    $("tabInvestor").addEventListener("click", () => setView("investor"));
    $("tabAnalytics").addEventListener("click", () => setView("analytics"));

    $("cohortFilter")
      .querySelectorAll(".seg-btn")
      .forEach((btn) => {
        btn.addEventListener("click", () => {
          state.cohort = btn.dataset.cohort;
          $("cohortFilter").querySelectorAll(".seg-btn").forEach((b) => b.classList.toggle("is-active", b === btn));
          renderMapLayers();
        });
      });
    $("zoneFilter").addEventListener("change", (e) => {
      state.zone = e.target.value;
      renderMapLayers();
    });
    $("routesToggle").addEventListener("change", (e) => {
      state.showRoutes = e.target.checked;
      renderMapLayers();
    });

    $("sensCost").addEventListener("change", (e) => {
      state.sensCost = e.target.value;
      renderSensitivityTable();
    });
    $("sensDisc").addEventListener("change", (e) => {
      state.sensDisc = e.target.value;
      renderSensitivityTable();
    });
    $("sensShare").addEventListener("change", (e) => {
      state.sensShare = e.target.value;
      renderSensitivityTable();
    });

    if (state.view === "analytics") setView("analytics");
  }

  init();
})();
