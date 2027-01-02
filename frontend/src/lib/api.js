import { t } from "./i18n.js";
// Relative URLs so the UI works behind Home Assistant Ingress.
const BASE = "api/v1";

// A hanging request must not block the browser's few connections to Home Assistant
const TIMEOUT_MS = 60 * 1000;
// A photo from the phone over a slow mobile connection
const PICTURE_TIMEOUT_MS = 3 * TIMEOUT_MS;

/**
 * Renew the Home Assistant Ingress session through HA's own connection in the parent page.
 *
 * The Supervisor expires the ingress_session cookie after a while without validation;
 * HA's frontend renews it only while its panel is active, so a tab or app in the
 * background comes back with "401: Unauthorized". The panel page is same-origin.
 */
export async function renewIngressSession() {
  try {
    const hass = window.parent?.document.querySelector("home-assistant")?.hass;
    if (!hass || window.parent === window) return false;
    const result = await hass.callWS({ type: "supervisor/api", endpoint: "/ingress/session", method: "post" });
    if (!result?.session) return false;
    const secure = window.location.protocol === "https:" ? ";Secure" : "";
    document.cookie = `ingress_session=${result.session};path=/api/hassio_ingress/;SameSite=Strict${secure}`;
    return true;
  } catch {
    return false;
  }
}

async function send(method, path, body, slow) {
  // A picture goes as it is
  const raw = body instanceof Blob;
  return fetch(`${BASE}${path}`, {
    method,
    headers: body === undefined ? {} : { "content-type": raw ? body.type : "application/json" },
    body: body === undefined || raw ? body : JSON.stringify(body),
    signal: AbortSignal.timeout(raw || slow ? PICTURE_TIMEOUT_MS : TIMEOUT_MS),
  });
}

async function request(method, path, body, blob = false) {
  let response;
  try {
    response = await send(method, path, body, blob);
    // Expired ingress session: renew once and repeat the request
    if (response.status === 401 && (await renewIngressSession())) response = await send(method, path, body, blob);
  } catch (err) {
    if (err.name === "TimeoutError") throw new Error(t("Keine Antwort vom Server (Zeitüberschreitung)"));
    throw err;
  }
  if (response.status === 401) {
    throw new Error(t("Sitzung bei Home Assistant abgelaufen – bitte die Seite neu laden"));
  }
  if (blob && response.ok) return response.blob();
  // Server errors may come as plain text ("Internal Server Error")
  const text = response.status === 204 ? "" : await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    if (response.ok) throw new Error(t("Ungültige Antwort vom Server"));
  }
  if (!response.ok) {
    if (response.status >= 500 && !data?.detail) {
      throw new Error(t("Serverfehler ({status}) – Details im Log der App", { status: response.status }));
    }
    let detail = Array.isArray(data?.detail) ? data.detail.map((e) => e.msg).join("; ") : data?.detail;
    // Refused with a key instead of a text: the page asking has the words for it
    const reason = detail?.reason;
    if (reason) detail = reason;
    // The one message of the backend every view meets while Home Assistant restarts
    if (detail === "Not connected to Home Assistant") detail = t("keine Verbindung zu Home Assistant");
    // The status tells "not ready yet" (503) from a failure
    throw Object.assign(new Error(detail ?? `${response.status} ${response.statusText}`), { status: response.status, reason });
  }
  return data;
}

export const api = {
  health: () => request("GET", "/health"),
  discovery: () => request("GET", "/discovery"),
  catalog: () => request("GET", "/catalog"),
  preview: (haDeviceId, profile, overrides) =>
    overrides
      ? request("POST", `/devices/${encodeURIComponent(haDeviceId)}/preview`, { profile, role_overrides: overrides })
      : request("GET", `/devices/${encodeURIComponent(haDeviceId)}/preview`),
  entities: (haDeviceId, others = false) => request("GET", `/devices/${encodeURIComponent(haDeviceId)}/entities${others ? "?others=true" : ""}`),
  config: () => request("GET", "/config"),
  addDevice: (haDeviceId, profile, overrides) =>
    request("POST", "/config/devices", { ha_device_id: haDeviceId, profile, role_overrides: overrides ?? {} }),
  parameters: (configDeviceId) => request("GET", `/config/devices/${encodeURIComponent(configDeviceId)}/parameters`),
  removeDevice: (configDeviceId) => request("DELETE", `/config/devices/${encodeURIComponent(configDeviceId)}`),
  updateDevice: (configDeviceId, changes) =>
    request("PATCH", `/config/devices/${encodeURIComponent(configDeviceId)}`, changes),
  site: () => request("GET", "/site"),
  sources: () => request("GET", "/sources"),
  summary: () => request("GET", "/setup/summary"),
  startTest: (configDeviceId) =>
    request("POST", `/config/devices/${encodeURIComponent(configDeviceId)}/test?confirm=true`),
  testState: (configDeviceId) => request("GET", `/config/devices/${encodeURIComponent(configDeviceId)}/test`),
  abortTest: (configDeviceId) => request("POST", `/config/devices/${encodeURIComponent(configDeviceId)}/test/abort`),
  completeSetup: () => request("POST", "/setup/complete"),
  setTariff: (tariff) => request("PUT", "/config/tariff", tariff),
  setPriceWeather: (allowed) => request("PUT", "/config/tariff/price-weather", { allowed }),
  setEnergyCharts: (zone) => request("PUT", "/config/tariff/energy-charts", { zone }),
  tariffExchange: () => request("GET", "/tariff/exchange"),
  setForecast: (planes) => request("PUT", "/config/forecast", planes),
  tariffSeries: (entityId) =>
    request("GET", entityId ? `/tariff/series?entity_id=${encodeURIComponent(entityId)}` : "/tariff/series"),
  forecastSeries: (hours = null) => request("GET", `/forecast/series${hours ? `?hours=${hours}` : ""}`),
  plan: () => request("GET", "/plan"),
  latestPlan: () => request("GET", "/plan/latest"),
  control: () => request("GET", "/control"),
  takeover: () => request("GET", "/control/takeover"),
  controlLog: (hours, deviceId) =>
    request("GET", `/control/log?hours=${hours}${deviceId ? `&device_id=${encodeURIComponent(deviceId)}` : ""}`),
  settingsLog: (days) => request("GET", `/settings/log?days=${days}`),
  setTakeover: (body, confirm = false) => request("PUT", `/control/takeover${confirm ? "?confirm=true" : ""}`, body),
  setDeviceOverride: (id, body) => request("PUT", `/control/devices/${encodeURIComponent(id)}`, body),
  clearDeviceOverride: (id) => request("DELETE", `/control/devices/${encodeURIComponent(id)}`),
  setLiveControl: (id, shown) => request("PUT", `/control/devices/${encodeURIComponent(id)}/live`, { shown }),
  setStrategyOverride: (body) => request("PUT", "/control/strategy", body),
  clearStrategyOverride: () => request("DELETE", "/control/strategy"),
  setBatteryOverride: (id, body) => request("PUT", `/control/batteries/${encodeURIComponent(id)}`, body),
  clearBatteryOverride: (id) => request("DELETE", `/control/batteries/${encodeURIComponent(id)}`),
  setPriorities: (order) => request("PUT", "/control/priorities", order),
  setPriorityConditions: (deviceId, conditions) =>
    request("PUT", `/control/priorities/${encodeURIComponent(deviceId)}/conditions`, conditions),
  live: () => request("GET", "/live"),
  candidates: () => request("GET", "/entities/candidates"),
  vehicles: () => request("GET", "/config/vehicles"),
  batteries: () => request("GET", "/config/batteries"),
  categories: () => request("GET", "/config/categories"),
  setDeviceKind: (id, kind) => request("PUT", `/config/devices/${encodeURIComponent(id)}/kind`, { kind }),
  setBatteryModules: (id, modules) => request("PUT", `/config/devices/${encodeURIComponent(id)}/battery-modules`, { modules }),
  setBatteryCost: (id, cost) => request("PUT", `/config/devices/${encodeURIComponent(id)}/battery-cost`, cost),
  setBatteryShortName: (id, shortName) => request("PUT", `/config/devices/${encodeURIComponent(id)}/short-name`, { short_name: shortName }),
  setDeviceProfile: (id, profile) => request("PUT", `/config/devices/${encodeURIComponent(id)}/profile`, { profile }),
  setDeviceEnabled: (id, enabled) => request("PUT", `/config/devices/${encodeURIComponent(id)}/enabled`, { enabled }),
  setDeviceReload: (id, minutes) => request("PUT", `/config/devices/${encodeURIComponent(id)}/reload`, { minutes }),
  integrationReloads: () => request("GET", "/integration-reloads"),
  setDeviceCharger: (id, settings) => request("PUT", `/config/devices/${encodeURIComponent(id)}/charger`, settings),
  setStartHint: (id, enabled) => request("PUT", `/config/devices/${encodeURIComponent(id)}/start-hint`, { enabled }),
  chargers: () => request("GET", "/chargers"),
  setVehicles: (vehicles) => request("PUT", "/config/vehicles", vehicles),
  setCharging: (profiles) => request("PUT", "/config/charging", profiles),
  setVehicleDetection: (id, body) => request("PUT", `/config/devices/${encodeURIComponent(id)}/vehicle-detection`, body),
  setPlugged: (deviceId, plugged) => request("PUT", `/control/chargers/${encodeURIComponent(deviceId)}`, { plugged }),
  chooseVehicle: (wallboxId, vehicleId) => request("PUT", `/control/vehicles/${encodeURIComponent(wallboxId)}`, { vehicle_id: vehicleId }),
  addManual: (body) => request("POST", "/config/devices/manual", body),
  directProfiles: () => request("GET", "/direct/profiles"),
  integrationLink: () => request("GET", "/integration/link"),
  mcpLink: () => request("GET", "/mcp/link"),
  createMcpKey: () => request("POST", "/mcp/key"),
  revokeMcpKey: () => request("DELETE", "/mcp/key"),
  setMcpSettings: (body) => request("PUT", "/config/mcp", body),
  integrationSettings: () => request("GET", "/config/integration"),
  display: () => request("GET", "/config/display"),
  optimizers: () => request("GET", "/optimizers"),
  batteryModules: () => request("GET", "/battery-modules"),
  batteryModuleHistory: (device, day = null) =>
    request("GET", `/battery-modules/history?${new URLSearchParams({ device, ...(day ? { day } : {}) })}`),
  optimizerHistory: (string, day = null) =>
    request("GET", `/optimizers/history?${new URLSearchParams({ string, ...(day ? { day } : {}) })}`),
  setOptimizers: (body) => request("PUT", "/config/optimizers", body),
  useOptimizers: (entryId, used) => request("PUT", `/config/optimizers/entries/${encodeURIComponent(entryId)}`, { used }),
  setDisplay: (body) => request("PUT", "/config/display", body),
  setScene: (body) => request("PUT", "/config/display/scene", body),
  // Pictures of building plans under the floor plans; place: {site, building, floor}
  sitePictures: (site) => request("GET", `/site-pictures?${new URLSearchParams({ site })}`),
  sitePicture: (place) => request("GET", `/site-picture?${new URLSearchParams(place)}`, undefined, true),
  putSitePicture: (place, picture) => request("PUT", `/site-picture?${new URLSearchParams(place)}`, picture),
  fitSitePicture: (place, fit) => request("PUT", `/site-picture/fit?${new URLSearchParams(place)}`, fit),
  deleteSitePicture: (place) => request("DELETE", `/site-picture?${new URLSearchParams(place)}`),
  siteAwnings: () => request("GET", "/scene/awnings"),
  siteScene: (id = null) => request("GET", `/scene${id ? `?${new URLSearchParams({ id })}` : ""}`),
  setSiteScene: (body) => request("PUT", "/scene", body),
  checkSiteScene: (body) => request("POST", "/scene/check", body),
  sceneUsage: () => request("GET", "/scene/usage"),
  sceneAreas: () => request("GET", "/scene/areas"),
  sceneEntities: (ids = null) => request("GET", `/scene/entities${ids ? `?${new URLSearchParams({ ids: ids.join(",") })}` : ""}`),
  undoSiteScene: (id) => request("POST", `/scene/undo?${new URLSearchParams({ id })}`),
  deleteSiteScene: (id) => request("DELETE", `/scene/${encodeURIComponent(id)}`),
  fetchSiteClimate: (site) => request("POST", "/scene/climate", site),
  setClimateConsent: (allowed) => request("PUT", "/scene/climate/consent", { allowed }),
  setSiteShading: (id, body) => request("PUT", `/scene/shading?${new URLSearchParams({ id })}`, body),
  house: () => request("GET", "/config/house"),
  setHouse: (body) => request("PUT", "/config/house", body),
  houseModel: (deviceId) => request("GET", `/heat_pump/${encodeURIComponent(deviceId)}/house_model`),
  setClimate: (body) => request("PUT", "/house/climate", body),
  heatPumpStatus: () => request("GET", "/heat_pump/status"),
  heatingStats: (deviceId, period) => request("GET", `/heat_pump/${encodeURIComponent(deviceId)}/stats?period=${encodeURIComponent(period)}`),
  setHeatPumpFlowLimits: (deviceId, body) => request("PUT", `/heat_pump/${encodeURIComponent(deviceId)}/flow_limits`, body),
  heatPumpDeadband: (deviceId) => request("GET", `/heat_pump/${encodeURIComponent(deviceId)}/deadband`),
  setHeatPumpDeadband: (deviceId, deadbandK) => request("PUT", `/heat_pump/${encodeURIComponent(deviceId)}/deadband`, { deadband_k: deadbandK }),
  heatPumpWriteNow: (deviceId) => request("POST", `/heat_pump/${encodeURIComponent(deviceId)}/write_now`),
  setHeatPumpWriting: (deviceId, active) => request("PUT", `/heat_pump/${encodeURIComponent(deviceId)}/writing`, { active }),
  setHeatPumpCurveStart: (deviceId, slope, shiftK) =>
    request("PUT", `/heat_pump/${encodeURIComponent(deviceId)}/curve_start`, { slope, shift_k: shiftK }),
  takeHeatPumpCurveStart: (deviceId, origin) =>
    request("POST", `/heat_pump/${encodeURIComponent(deviceId)}/curve_start/${origin}`),
  heatPumpCurve: (deviceId) => request("GET", `/heat_pump/${encodeURIComponent(deviceId)}/curve`),
  setHeatPumpCurvePoint: (deviceId, outsideC, flowC) =>
    request("PUT", `/heat_pump/${encodeURIComponent(deviceId)}/curve/point`, { outside_c: outsideC, flow_c: flowC }),
  clearHeatPumpCurvePoints: (deviceId) => request("DELETE", `/heat_pump/${encodeURIComponent(deviceId)}/curve/points`),
  restartHeatPumpCurve: (deviceId) => request("POST", `/heat_pump/${encodeURIComponent(deviceId)}/curve/restart`),
  heatPumpShadowWrites: (deviceId, days = 7) =>
    request("GET", `/heat_pump/${encodeURIComponent(deviceId)}/shadow_writes?days=${days}`),
  heatPumpHistory: (deviceId, hours = 24) =>
    request("GET", `/heat_pump/${encodeURIComponent(deviceId)}/history?hours=${hours}`),
  heatPumpPreview: (deviceId, { days = 2, slope = null, shiftK = null } = {}) => {
    const params = new URLSearchParams({ days: String(days) });
    if (slope != null) params.set("slope", String(slope));
    if (shiftK != null) params.set("shift_k", String(shiftK));
    return request("GET", `/heat_pump/${encodeURIComponent(deviceId)}/preview?${params}`);
  },
  setIntegrationSettings: (body) => request("PUT", "/config/integration", body),
  directStatus: () => request("GET", "/direct/status"),
  addDirect: (body) => request("POST", "/config/devices/direct", body),
  eebusStatus: (host, port) => request("GET", `/eebus/status?${new URLSearchParams({ host, ...(port ? { port } : {}) })}`),
  // address: {ip, port} of a wallbox in another network segment (optional)
  eebusTrust: (ski, host, port, address = null) =>
    request("POST", `/eebus/trust/${encodeURIComponent(ski)}?${new URLSearchParams({ host, ...(port ? { port } : {}) })}`, address),
  updateManual: (configDeviceId, body) =>
    request("PUT", `/config/devices/manual/${encodeURIComponent(configDeviceId)}`, body),
  measurements: () => request("GET", "/config/measurements"),
  setMeasurements: (choices) => request("PUT", "/config/measurements", choices),
  setLoadPlants: (ids) => request("PUT", "/config/measurements/plants", ids),
  pendingRestore: () => request("GET", "/device-test/pending-restore"),
  restoreAfterTest: () => request("POST", "/device-test/restore?confirm=true"),
  efficiencyHistory: (days) => request("GET", `/efficiency/history?days=${days}`),
  pvLearning: () => request("GET", "/pv-learning"),
  appliances: () => request("GET", "/appliances/usage"),
  // finish_by: ISO time, null: within a day
  startAppliance: (id, finishBy) => request("POST", `/appliances/${encodeURIComponent(id)}/start`, { finish_by: finishBy }),
  cancelStart: (loadId) => request("DELETE", `/integration/loads/${encodeURIComponent(loadId)}`),
  setStartEntity: (id, entityId) => request("PUT", `/config/devices/${encodeURIComponent(id)}/start-entity`, { entity_id: entityId }),
  pvPlanes: (days) => request("GET", `/analysis/pv-planes?days=${days}`),
  review: (days) => request("GET", `/analysis/review?days=${days}`),
  planTiming: () => request("GET", "/analysis/plan-timing"),
  pvSun: (refresh = false) => request("GET", `/pv-learning/sun${refresh ? "?refresh=true" : ""}`),
  dataInventory: (refresh = false, entities = []) => {
    const query = new URLSearchParams();
    if (refresh) query.set("refresh", "true");
    if (entities.length) query.set("entities", entities.join(","));
    return request("GET", `/data-inventory${query.size ? `?${query}` : ""}`);
  },
  learningSources: () => request("GET", "/config/learning-sources"),
  setLearningSources: (sources) => request("PUT", "/config/learning-sources", sources),
  enterVehicleSoc: (id, soc) => request("PUT", `/vehicles/${encodeURIComponent(id)}/soc`, { soc_pct: soc }),
  dayContext: () => request("GET", "/config/day-context"),
  setDayContext: (settings) => request("PUT", "/config/day-context", settings),
  learningSourceQuality: () => request("GET", "/config/learning-sources/quality"),
  restartPlaneLearning: (key) => request("POST", `/pv-learning/planes/${encodeURIComponent(key)}/restart`),
  weatherEntities: () => request("GET", "/weather/entities"),
  energy: (period) => request("GET", `/energy?period=${encodeURIComponent(period)}`),
  efficiency: (configDeviceId) => request("GET", `/config/devices/${encodeURIComponent(configDeviceId)}/efficiency`),
  capacity: (configDeviceId) => request("GET", `/config/devices/${encodeURIComponent(configDeviceId)}/capacity`),
  history: (hours = 24, end = null, exchange = false) =>
    request("GET", `/history?hours=${hours}${end ? `&end=${encodeURIComponent(end.toISOString())}` : ""}${exchange ? "&exchange=true" : ""}`),
  shadow: (hours = 48) => request("GET", `/shadow?hours=${hours}`),
  setOptimizer: (settings) => request("PUT", "/config/optimizer", settings),
  costHistory: (days) => request("GET", `/costs/history?days=${days}`),
  batteryScenarios: () => request("GET", "/config/battery-scenarios"),
  setBatteryScenarios: (scenarios) => request("PUT", "/config/battery-scenarios", scenarios),
  deviceCatalog: () => request("GET", "/config/device-catalog"),
  setDeviceCatalog: (settings) => request("PUT", "/config/device-catalog", settings),
  searchDevices: (kind, text) => request("GET", `/device-catalog/${kind}/search?q=${encodeURIComponent(text)}`),
  // query: URLSearchParams with q, sort, page and the filters by name
  findModules: (query) => request("GET", `/device-catalog/module/search?${query}`),
  moduleFilters: () => request("GET", "/device-catalog/module/filters"),
  catalogDevice: (kind, id) => request("GET", `/device-catalog/${kind}/${encodeURIComponent(id)}`),
  existingBatteryScenario: () => request("GET", "/analysis/battery-scenarios/existing"),
  batterySimulation: (days, strategies) =>
    request("GET", `/analysis/battery-scenarios?days=${days}${strategies.map((s) => `&strategy=${s}`).join("")}`),
  recommendations: () => request("GET", "/recommendations"),
  consumerStats: (period, deviceId = null, vehicleId = null) => {
    const query = new URLSearchParams({ period });
    if (deviceId) query.set("device_id", deviceId);
    if (vehicleId) query.set("vehicle_id", vehicleId);
    return request("GET", `/consumer-stats?${query}`);
  },
  evccPreview: (source) => request("POST", "/consumer-stats/import/evcc/preview", source),
  evccImport: (body) => request("POST", "/consumer-stats/import/evcc", body),
  evccRemove: () => request("DELETE", "/consumer-stats/import/evcc"),
  dismissRecommendation: (id, fingerprint) => request("POST", "/recommendations/dismiss", { id, fingerprint }),
  setOverrides: (configDeviceId, overrides) =>
    request("PUT", `/config/devices/${encodeURIComponent(configDeviceId)}/role_overrides`, overrides),
};
