import { LitElement, html, svg, css, nothing } from "../../vendor/lit-all.min.js";
import * as THREE from "../../vendor/three/three.module.js";
import { buildGround, buildObject, footprint } from "../lib/site/build.js";
import { daylight, season, sceneDirection, sunPosition } from "../lib/site/sun.js";
import { formatPower } from "../lib/format.js";
import { t } from "../lib/i18n.js";

const RAD = Math.PI / 180;
const SNAP = 0.25;
const ROTATE_SNAP = 15;
// The camera's direction (° in the scene, 225 = from the front left) and height over the ground per metre away
const VIEW_AZIMUTH = 225;
const VIEW_TILT = { start: 0.82, min: 0.3, max: 2.2 };
// Colours of the energy by where it comes from or goes
const FLOW = { pv: "#f5c542", battery: "#2ed3c6", import: "#ff5a5a", export: "#3ddc84", vehicle: "#a78bfa", load: "#ff9f43" };
const ACTIVE_W = 20;
// From this width the labels stand in columns at both sides, the scene between them
const COLUMNS_FROM = 640;
const GAP = 6;

/** Stars as one shadow list: scattered once, the same on every page. */
const STARS = (() => {
  let seed = 7;
  const random = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  return Array.from({ length: 90 }, () => `${Math.round(random() * 2400)}px ${Math.round(random() * 900)}px 0 ${random() < 0.15 ? 1 : 0}px rgba(255,255,255,${(0.4 + random() * 0.6).toFixed(2)})`).join(",");
})();

/**
 * The property as a 3D scene with the live values: buildings, PV on their roofs, battery, grid,
 * wallboxes and consumers, energy flowing between them, light and sky by the sun's position.
 * In editing mode objects are picked and dragged; changes go out as events, the owner keeps the site.
 *
 * Events: "select" {id|null}, "move" {id, x, z}, "rotate" {id, rotation}.
 *
 * Mouse: drag moves (objects while editing, else the view), Shift+drag turns an object, the right
 * button turns and tilts the view, the wheel zooms.
 */
export class SfSiteScene extends LitElement {
  static properties = {
    site: { attribute: false },
    live: { attribute: false },
    planes: { attribute: false },
    location: { attribute: false },
    snow: { type: Boolean },
    editing: { type: Boolean },
    selected: { type: String },
    // For trying the light: a moment other than now
    moment: { attribute: false },
    _labels: { state: true },
  };

  static styles = css`
    :host { display: block; position: relative; overflow: hidden; border-radius: 12px; min-height: 320px; container-type: inline-size;
      background: linear-gradient(var(--sky-top, #0b1020), var(--sky-horizon, #1d2a4a)); touch-action: none; }
    .stars { position: absolute; left: 0; top: 0; width: 1px; height: 1px; border-radius: 50%; pointer-events: none; }
    .moon { position: absolute; right: 9%; top: 9%; width: 34px; height: 34px; border-radius: 50%; pointer-events: none;
      background: radial-gradient(circle at 40% 40%, #fffbe8, #e7e1c4); box-shadow: 0 0 24px rgba(255, 248, 220, 0.5); }
    canvas { display: block; width: 100%; height: 100%; position: absolute; inset: 0; }
    .labels { position: absolute; inset: 0; pointer-events: none; }
    .leaders { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }
    .leaders line { stroke: rgba(220, 230, 245, 0.55); stroke-width: 1; stroke-dasharray: 3 3; }
    .leaders circle { fill: rgba(235, 242, 255, 0.9); }
    .leaders g.hidden { display: none; }
    .label { position: absolute; left: 0; top: 0; min-width: 120px; max-width: 200px; padding: 7px 10px 8px;
      border-radius: 10px; background: rgba(15, 22, 38, 0.82); border: 1px solid rgba(255, 255, 255, 0.12);
      color: #e9eef6; font: 12px/1.3 system-ui, sans-serif; backdrop-filter: blur(4px); will-change: transform;
      box-shadow: 0 4px 16px rgba(0, 0, 0, 0.3); }
    .label .title { color: #aab4c4; font-size: 11px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .label .value { font-size: 19px; font-weight: 600; letter-spacing: -0.01em; font-variant-numeric: tabular-nums; }
    .label .sub { display: flex; justify-content: space-between; gap: 8px; color: #aab4c4; font-size: 11px; font-variant-numeric: tabular-nums; }
    .label .bar { height: 4px; border-radius: 2px; background: rgba(255, 255, 255, 0.12); margin: 4px 0 3px; overflow: hidden; }
    .label .bar > span { display: block; height: 100%; border-radius: 2px; }
    .label.hidden { display: none; }
    .label.compact { min-width: 0; padding: 3px 8px; border-radius: 999px; display: flex; gap: 6px; align-items: baseline; }
    .label.compact .value { font-size: 12px; font-weight: 600; }
    /* Narrow scenes (phones): every label one small line */
    @container (max-width: 560px) {
      .label { min-width: 0; padding: 3px 7px; border-radius: 8px; }
      .label .title { font-size: 10px; }
      .label .value { font-size: 13px; }
      .label .bar, .label .sub { display: none; }
    }
  `;

  constructor() {
    super();
    this.site = null;
    this.live = null;
    this.planes = [];
    this.location = null;
    this.snow = false;
    this.editing = false;
    this.selected = null;
    this.moment = null;
    this._labels = [];
    this._azimuth = VIEW_AZIMUTH;
    this._tilt = VIEW_TILT.start;
    this._zoom = 1;
    this._target = new THREE.Vector3();
    this._objects = new Map();
    this._flows = [];
    this._lookKey = null;
  }

  render() {
    return html`
      <div class="stars" style="box-shadow: ${STARS}"></div>
      <div class="moon"></div>
      <svg class="leaders">${this._labels.map((label) => svg`<g data-id=${label.id}><line></line><circle r="3"></circle></g>`)}</svg>
      <div class="labels">
        ${this._labels.map((label) => label.compact
          ? html`<div class="label compact" data-id=${label.id} data-side=${label.side ?? "auto"}><span class="title">${label.title}</span> <span class="value">${label.value}</span></div>`
          : html`<div class="label" data-id=${label.id} data-side=${label.side ?? "auto"}>
          <div class="title">${label.title}</div>
          <div class="value" style=${label.color ? `color: ${label.color}` : ""}>${label.value}</div>
          ${label.bar !== undefined && label.bar !== null
            ? html`<div class="bar"><span style="width: ${Math.round(Math.min(Math.max(label.bar, 0), 1) * 100)}%; background: ${label.barColor}"></span></div>`
            : nothing}
          ${label.sub ? html`<div class="sub"><span>${label.sub[0]}</span><span>${label.sub[1] ?? ""}</span></div>` : nothing}
        </div>`)}
      </div>
    `;
  }

  firstUpdated() {
    this._renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this._renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this._renderer.shadowMap.enabled = true;
    this._renderer.shadowMap.type = THREE.PCFShadowMap;
    this._renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this._renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderRoot.prepend(this._renderer.domElement);
    this._scene = new THREE.Scene();
    this._camera = new THREE.OrthographicCamera(-10, 10, 10, -10, 0.1, 500);
    this._hemi = new THREE.HemisphereLight("#cfe3ff", "#3a3f2e", 1);
    this._sun = new THREE.DirectionalLight("#fff1d6", 2.4);
    this._sun.castShadow = true;
    this._sun.shadow.mapSize.set(2048, 2048);
    this._sun.shadow.bias = -0.0006;
    this._sun.shadow.normalBias = 0.03;
    this._moon = new THREE.DirectionalLight("#9db4ff", 0.3);
    this._moon.position.set(-30, 40, 20);
    this._scene.add(this._hemi, this._sun, this._sun.target, this._moon);
    this._glass = new THREE.MeshStandardMaterial({ color: "#28313f", emissive: new THREE.Color("#ffbf66"), emissiveIntensity: 0, roughness: 0.25, metalness: 0.1 });
    this._dotGeometry = new THREE.SphereGeometry(0.13, 10, 8);
    this._resize = new ResizeObserver(() => this._fit());
    this._resize.observe(this);
    this._bindPointer();
    this._rebuild();
    this._loop();
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    cancelAnimationFrame(this._frame);
    this._resize?.disconnect();
    this._renderer?.dispose();
  }

  connectedCallback() {
    super.connectedCallback();
    if (this._renderer) this._loop();
  }

  updated(changed) {
    if (!this._renderer) return;
    if (changed.has("snow") || changed.has("planes") || this._lookKey !== this._currentLookKey() || (changed.has("site") && this._siteKey !== this._shapeKey())) this._rebuild();
    else if (changed.has("live") || changed.has("site") || changed.has("moment")) this._apply();
    if (changed.has("selected") || changed.has("editing")) this._highlight();
  }

  /** Turn the view a quarter (+1 clockwise, -1 back) or reset it. */
  turn(step) {
    if (step === 0) {
      this._azimuth = VIEW_AZIMUTH;
      this._tilt = VIEW_TILT.start;
      this._target.set(0, 0, 0);
      this._zoom = 1;
    } else {
      this._azimuth = Math.round((this._azimuth + step * 90) / 45) * 45;
    }
    this._fit();
  }

  zoom(factor) {
    this._zoom = Math.min(Math.max(this._zoom * factor, 0.4), 6);
    this._fit();
  }

  _now() {
    return this.moment ?? new Date();
  }

  /** The site without its brightness: what the meshes are built from. */
  _shapeKey() {
    return JSON.stringify(this.site ?? {}, (key, value) => (key === "night_brightness" || key === "day_brightness" ? undefined : value));
  }

  _currentLookKey() {
    const look = this._look();
    return `${look.season}|${look.snow}|${this.site?.quality ?? "high"}`;
  }

  _look() {
    const effects = this.site?.effects ?? {};
    return {
      season: effects.seasons === false ? "summer" : season(this._now(), this.location?.latitude ?? 50),
      snow: effects.snow !== false && this.snow,
      glass: this._glass,
    };
  }

  /** Shadows and edges by the scene's quality (lower for weak tablets). */
  _quality() {
    const quality = this.site?.quality ?? "high";
    this._renderer.setPixelRatio(Math.min(window.devicePixelRatio, quality === "high" ? 2 : 1));
    this._renderer.shadowMap.enabled = quality !== "low";
    const size = quality === "high" ? 2048 : 1024;
    if (this._sun.shadow.mapSize.x !== size) {
      this._sun.shadow.mapSize.set(size, size);
      this._sun.shadow.map?.dispose();
      this._sun.shadow.map = null;
    }
  }

  /** Everything built anew: after a change of the site, the season or snow. */
  _rebuild() {
    for (const child of [...this._scene.children]) {
      if (child.userData.siteContent) this._scene.remove(child);
    }
    this._objects.clear();
    this._flows = [];
    this._lookKey = this._currentLookKey();
    this._siteKey = this._shapeKey();
    const site = this.site;
    if (!site) return;
    this._quality();
    const look = this._look();
    const ground = buildGround(site, look);
    ground.userData.siteContent = true;
    this._scene.add(ground);
    for (const object of site.objects) {
      const group = buildObject(object, look);
      group.userData.siteContent = true;
      group.userData.object = object;
      this._objects.set(object.id, group);
      this._scene.add(group);
    }
    this._buildFlows();
    this._fit();
    this._apply();
    this._highlight();
  }

  _hub() {
    const objects = this.site?.objects ?? [];
    return objects.find((o) => o.kind === "building" && o.hub) ?? objects.find((o) => o.kind === "building") ?? null;
  }

  /** Where a line leaves an object: the middle of its side towards the hub, at the ground. */
  _port(object, toward) {
    const { width, depth } = footprint(object);
    const dx = toward.x - object.x;
    const dz = toward.z - object.z;
    if (Math.abs(dx) * depth > Math.abs(dz) * width) {
      return new THREE.Vector3(object.x + Math.sign(dx) * (width / 2 + 0.3), 0.07, object.z);
    }
    return new THREE.Vector3(object.x, 0.07, object.z + Math.sign(dz) * (depth / 2 + 0.3));
  }

  /** A line along the ground from an object to the hub: first along x, then along z. */
  _route(object, hub) {
    const from = this._port(object, hub);
    const to = this._port(hub, object);
    const corner = new THREE.Vector3(to.x, 0.07, from.z);
    const points = [from, corner, to].filter((p, i, all) => i === 0 || p.distanceTo(all[i - 1]) > 0.05);
    return points;
  }

  _buildFlows() {
    const hub = this._hub();
    if (!hub) return;
    for (const object of this.site.objects) {
      if (object.id === hub.id) continue;
      const kind = (object.pv ?? []).some((array) => array.plane) ? "pv"
        : object.kind === "battery" ? "battery"
        : object.kind === "grid" ? "grid"
        : object.kind === "wallbox" ? "vehicle"
        : object.kind === "consumer" ? "load" : null;
      if (!kind) continue;
      const points = this._route(object, hub);
      const lengths = points.slice(1).map((p, i) => p.distanceTo(points[i]));
      const total = lengths.reduce((s, l) => s + l, 0);
      const group = new THREE.Group();
      group.userData.siteContent = true;
      const trackMat = new THREE.MeshBasicMaterial({ color: "#7d8796", transparent: true, opacity: 0.35 });
      points.slice(1).forEach((p, i) => {
        const a = points[i];
        const len = lengths[i];
        const track = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.02, len + 0.12), trackMat);
        track.position.copy(a).add(p).multiplyScalar(0.5);
        track.lookAt(p.x, track.position.y, p.z);
        group.add(track);
      });
      const dotMat = new THREE.MeshBasicMaterial({ color: FLOW[kind === "grid" ? "import" : kind] });
      const dots = new THREE.InstancedMesh(this._dotGeometry, dotMat, 8);
      dots.count = 0;
      group.add(dots);
      this._scene.add(group);
      this._flows.push({ object, kind, points, lengths, total, dots, trackMat, dotMat, power: 0, out: true, phase: Math.random() });
    }
  }

  /** Measured power per plane key: from the strings assigned to planes, else the plant split evenly over its planes. */
  _planePower() {
    const power = {};
    const byName = new Map(this.planes.map((p) => [p.name, p.key]));
    for (const plant of this.live?.pv ?? []) {
      const own = this.planes.filter((p) => p.device_id === plant.device_id);
      const named = (plant.strings ?? []).filter((s) => s.plane && byName.has(s.plane));
      if (named.length) {
        for (const string of named) power[byName.get(string.plane)] = (power[byName.get(string.plane)] ?? 0) + Math.max(string.power_w ?? 0, 0);
      } else if (own.length) {
        for (const plane of own) power[plane.key] = Math.max(plant.power_w ?? 0, 0) / own.length;
      }
    }
    return power;
  }

  /** The live values on the meshes and in the labels. */
  _apply() {
    const live = this.live;
    const site = this.site;
    if (!site) return;
    const sun = this.location ? sunPosition(this._now(), this.location.latitude, this.location.longitude) : { elevation: 35, azimuth: 180 };
    const light = daylight(sun);
    this._light(sun, light);
    const planePower = this._planePower();
    // A plane's power spread over its arrays by their modules
    const planeModules = {};
    for (const group of this._objects.values()) {
      for (const modules of group.userData.arrays ?? []) {
        if (modules.userData.plane) planeModules[modules.userData.plane] = (planeModules[modules.userData.plane] ?? 0) + modules.userData.modules;
      }
    }
    const arrayPower = (modules) => (planePower[modules.userData.plane] ?? 0) * (modules.userData.modules / (planeModules[modules.userData.plane] || 1));
    const consumers = new Map((live?.consumers ?? []).map((c) => [c.device_id, c]));
    const batteries = new Map((live?.batteries ?? []).map((b) => [b.device_id, b]));
    const load = live?.load_w ?? 0;
    this._glass.emissiveIntensity = light.windows * (0.35 + 0.9 * Math.min(Math.max(load, 0) / 3000, 1));
    const labels = [];
    const hub = this._hub();
    for (const [id, group] of this._objects) {
      const object = group.userData.object;
      const arrays = group.userData.arrays ?? [];
      const show = object.labels?.show !== false;
      const side = object.labels?.side ?? "auto";
      let pv = 0;
      for (const modules of arrays) {
        const watts = arrayPower(modules);
        pv += watts;
        // Glowing by the share of the modules' rated power
        modules.material.emissiveIntensity = this._look().snow ? 0 : 1.1 * Math.min(watts / (modules.userData.modules * modules.userData.wp), 1);
      }
      if (arrays.length && show) {
        labels.push({ id, side, title: `${object.name ?? ""} · PV`.replace(/^ · /, ""), value: formatPower(pv), color: "#f5c542" });
      }
      if (object.kind === "battery") {
        const battery = batteries.get(object.device) ?? live?.batteries?.[0];
        const soc = battery?.soc_pct;
        (group.userData.segments ?? []).forEach((segment, i) => {
          segment.material.emissiveIntensity = soc !== null && soc !== undefined && i < Math.round(soc / 10) ? 1.3 : 0;
        });
        if (show) {
          labels.push({
            id, side, title: object.name ?? t("Speicher"), value: soc === null || soc === undefined ? "–" : `${Math.round(soc)} %`,
            bar: soc === null || soc === undefined ? null : soc / 100, barColor: FLOW.battery,
            sub: battery ? [battery.power_w > ACTIVE_W ? t("lädt") : battery.power_w < -ACTIVE_W ? t("entlädt") : t("ruht"), formatPower(Math.abs(battery.power_w ?? 0), battery.display)] : null,
          });
        }
      }
      if (object.kind === "grid" && show) {
        const watts = live?.grid_w;
        labels.push({
          id, side, title: object.name ?? t("Netz"), value: formatPower(watts, live?.displays?.grid),
          color: watts === null || watts === undefined ? null : watts < -ACTIVE_W ? FLOW.export : watts > ACTIVE_W ? FLOW.import : null,
          sub: [watts > ACTIVE_W ? t("Bezug") : watts < -ACTIVE_W ? t("Einspeisung") : t("ausgeglichen")],
        });
      }
      if (object.kind === "wallbox") {
        const consumer = consumers.get(object.device);
        const charging = (consumer?.power_w ?? 0) > ACTIVE_W;
        const plugged = Boolean(consumer?.connected) || charging;
        if (group.userData.vehicle) group.userData.vehicle.visible = plugged;
        if (group.userData.led) group.userData.led.material.emissive.set(charging ? "#36e07f" : plugged ? "#ff9a2e" : "#000000");
        const level = consumer?.level;
        const percent = level !== null && level !== undefined && consumer?.level_unit === "%";
        if (show) {
          labels.push({
            id, side, title: consumer?.vehicle ?? object.name ?? t("Wallbox"),
            value: percent ? `${Math.round(level)} %` : formatPower(consumer?.power_w ?? 0, consumer?.display),
            bar: percent ? level / 100 : null, barColor: FLOW.vehicle,
            sub: [object.name ?? consumer?.name ?? "", formatPower(consumer?.power_w ?? 0, consumer?.display)],
          });
        }
      }
      if (object.kind === "consumer" && show) {
        const consumer = consumers.get(object.device);
        labels.push({ id, side, compact: true, title: object.name ?? consumer?.name ?? "", value: formatPower(consumer?.power_w ?? 0, consumer?.display) });
      }
    }
    if (hub && live) {
      labels.push({ id: `${hub.id}#home`, anchorOf: hub.id, offset: -1, title: t("Verbrauch Haus"), value: formatPower(load, live.displays?.load), color: "#8fc1ff" });
    }
    this._labels = labels;
    this._updateFlows(arrayPower, live, batteries, consumers);
  }

  _updateFlows(arrayPower, live, batteries, consumers) {
    for (const flow of this._flows) {
      const object = flow.object;
      let power = 0;
      let out = true;
      let color = FLOW[flow.kind];
      if (flow.kind === "pv") {
        power = (this._objects.get(object.id)?.userData.arrays ?? []).reduce((sum, modules) => sum + arrayPower(modules), 0);
      } else if (flow.kind === "battery") {
        const battery = batteries.get(object.device) ?? live?.batteries?.[0];
        power = Math.abs(battery?.power_w ?? 0);
        // Charging flows from the house to the battery
        out = (battery?.power_w ?? 0) < 0;
      } else if (flow.kind === "grid") {
        const watts = live?.grid_w ?? 0;
        power = Math.abs(watts);
        out = watts > 0;
        color = watts > 0 ? FLOW.import : FLOW.export;
      } else {
        power = Math.max(consumers.get(object.device)?.power_w ?? 0, 0);
        out = false;
      }
      flow.power = power > ACTIVE_W ? power : 0;
      flow.out = out;
      flow.dotMat.color.set(color);
      flow.trackMat.color.set(flow.power ? color : "#7d8796");
      flow.trackMat.opacity = flow.power ? 0.45 : 0.25;
      flow.dots.count = flow.power ? Math.min(2 + Math.round(flow.power / 800), 8) : 0;
    }
  }

  /** Sun, moon and sky for the sun's position. */
  _light(sun, light) {
    this.style.setProperty("--sky-top", light.sky.top);
    this.style.setProperty("--sky-horizon", light.sky.horizon);
    const stars = this.renderRoot.querySelector(".stars");
    const starry = this.site?.effects?.stars === false ? 0 : light.stars;
    if (stars) stars.style.opacity = String(starry);
    const moon = this.renderRoot.querySelector(".moon");
    if (moon) moon.style.opacity = String(starry);
    const direction = sceneDirection(sun.azimuth, this.site?.north ?? 0);
    const up = Math.tan(Math.max(sun.elevation, 2) * RAD);
    this._sun.position.set(direction.x * 40, up * 40, direction.z * 40);
    this._sun.target.position.set(0, 0, 0);
    this._sun.intensity = 2.6 * light.day;
    this._sun.color.set(light.glow > 0.3 ? "#ffd0a0" : "#fff1d6");
    this._sun.castShadow = light.day > 0.05 && (this.site?.quality ?? "high") !== "low";
    // The owner's brightness: night 0..1 (0.5 by default), day 0.4..1.3 (1 as computed)
    const night = this.site?.night_brightness ?? 0.5;
    const dayBrightness = this.site?.day_brightness ?? 1;
    this._hemi.intensity = (0.5 + 1.6 * night) * (1 - light.day) + 1.6 * light.day;
    this._hemi.color.set(light.day > 0.5 ? "#d6e8ff" : "#8a9ad0");
    this._moon.intensity = (0.5 + 1.8 * night) * light.stars;
    this._renderer.toneMappingExposure = (0.8 + 1.2 * night) * (1 - light.day) + dayBrightness * light.day;
    const span = Math.max(this.site?.width ?? 30, this.site?.depth ?? 24) / 2 + 6;
    const cam = this._sun.shadow.camera;
    cam.left = -span;
    cam.right = span;
    cam.top = span;
    cam.bottom = -span;
    cam.far = 140;
    cam.updateProjectionMatrix();
  }

  /** Camera from the front left (turned by quarter turns), the whole plot in view. */
  _fit() {
    if (!this._renderer) return;
    const width = this.clientWidth || 600;
    const height = this.clientHeight || 400;
    this._renderer.setSize(width, height, false);
    const angle = this._azimuth * RAD;
    const offset = new THREE.Vector3(Math.sin(angle), this._tilt, -Math.cos(angle)).multiplyScalar(80);
    // The whole plot in view: its corners (with room for roofs and labels) in the camera's frame
    const camera = this._camera;
    camera.position.copy(offset);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld();
    const w = (this.site?.width ?? 30) / 2 + 1.5;
    const d = (this.site?.depth ?? 24) / 2 + 1.5;
    let halfX = 1;
    let top = 1;
    let bottom = -1;
    for (const x of [-w, w]) {
      for (const z of [-d, d]) {
        for (const y of [-1, 9]) {
          const corner = new THREE.Vector3(x, y, z).applyMatrix4(camera.matrixWorldInverse);
          halfX = Math.max(halfX, Math.abs(corner.x));
          top = Math.max(top, corner.y);
          bottom = Math.min(bottom, corner.y);
        }
      }
    }
    // Room for the label columns at both sides
    const side = width >= COLUMNS_FROM ? Math.min(210, width * 0.2) : 0;
    const aspect = (width - 2 * side) / height;
    // A little room around it; the frame centred on the plot's middle height
    let halfY = ((top - bottom) / 2) * 1.06;
    const middle = (top + bottom) / 2;
    halfX *= 1.06;
    if (halfX / halfY > aspect) halfY = halfX / aspect;
    else halfX = halfY * aspect;
    halfX *= width / (width - 2 * side);
    camera.position.copy(this._target).add(offset);
    camera.lookAt(this._target);
    this._camera.left = -halfX;
    this._camera.right = halfX;
    // Narrow: the labels take the top in rows, the plot moves down below them
    this._camera.top = middle + halfY * (side ? 1 : 1.45);
    this._camera.bottom = middle - halfY;
    this._camera.zoom = this._zoom;
    this._camera.updateProjectionMatrix();
  }

  _loop() {
    cancelAnimationFrame(this._frame);
    const tick = (time) => {
      this._frame = requestAnimationFrame(tick);
      if (document.hidden || !this._renderer) return;
      this._animate(time / 1000);
      this._renderer.render(this._scene, this._camera);
      this._placeLabels();
    };
    this._frame = requestAnimationFrame(tick);
  }

  /** Dots travel along the lines, faster and more of them with more power. */
  _animate(seconds) {
    const matrix = new THREE.Matrix4();
    const at = new THREE.Vector3();
    for (const flow of this._flows) {
      if (!flow.dots.count) continue;
      const speed = 1.2 + 2.8 * Math.min(flow.power / 5000, 1);
      for (let i = 0; i < flow.dots.count; i++) {
        let along = ((seconds * speed) / flow.total + flow.phase + i / flow.dots.count) % 1;
        if (!flow.out) along = 1 - along;
        // From the object to the hub when out, else back
        this._pointAt(flow, along * flow.total, at);
        matrix.makeTranslation(at.x, at.y + 0.08, at.z);
        flow.dots.setMatrixAt(i, matrix);
      }
      flow.dots.instanceMatrix.needsUpdate = true;
    }
  }

  _pointAt(flow, distance, target) {
    let left = distance;
    for (let i = 0; i < flow.lengths.length; i++) {
      if (left <= flow.lengths[i] || i === flow.lengths.length - 1) {
        return target.lerpVectors(flow.points[i], flow.points[i + 1], Math.min(left / (flow.lengths[i] || 1), 1));
      }
      left -= flow.lengths[i];
    }
    return target.copy(flow.points[0]);
  }

  /** Labels follow their objects on the screen. */
  _placeLabels() {
    const width = this.clientWidth;
    const height = this.clientHeight;
    const columns = width >= COLUMNS_FROM;
    const point = new THREE.Vector3();
    const items = [];
    for (const element of this.renderRoot.querySelectorAll(".label")) {
      const [id, extra] = element.dataset.id.split("#");
      const group = this._objects.get(id);
      const leader = this.renderRoot.querySelector(`.leaders g[data-id="${element.dataset.id}"]`);
      if (!group) {
        element.classList.add("hidden");
        leader?.classList.add("hidden");
        continue;
      }
      // The line ends on the object: on top of it, the house's own consumption on its wall
      point.copy(group.userData.anchor ?? new THREE.Vector3(0, 2, 0));
      point.y = extra === "home" ? 2 : Math.max(point.y - 2, 0.8);
      group.localToWorld(point);
      point.project(this._camera);
      items.push({
        element, leader, hidden: point.z > 1, side: element.dataset.side ?? "auto",
        ax: ((point.x + 1) / 2) * width, ay: ((1 - point.y) / 2) * height,
        w: element.offsetWidth, h: element.offsetHeight,
      });
    }
    if (columns) {
      // Left and right column by where the object is; in each, top to bottom as the objects are
      for (const left of [true, false]) {
        const column = items.filter((item) => (item.side === "auto" ? item.ax < width / 2 : item.side === "left") === left).sort((a, b) => a.ay - b.ay);
        let y = GAP;
        for (const item of column) {
          item.y = Math.max(item.ay - item.h / 2, y);
          y = item.y + item.h + GAP;
        }
        // Past the bottom: push back up as far as needed
        let bottom = height - GAP;
        for (const item of [...column].reverse()) {
          item.y = Math.min(item.y, bottom - item.h);
          bottom = item.y - GAP;
        }
        for (const item of column) item.x = left ? GAP + 4 : width - item.w - GAP - 4;
      }
    } else {
      // Narrow: in rows along the top, ordered from left to right as the objects are
      let x = GAP;
      let y = GAP;
      let row = 0;
      for (const item of [...items].sort((a, b) => a.ax - b.ax)) {
        if (x + item.w > width - GAP && x > GAP) {
          x = GAP;
          y += row + GAP;
          row = 0;
        }
        item.x = x;
        item.y = y;
        x += item.w + GAP;
        row = Math.max(row, item.h);
      }
    }
    for (const item of items) {
      item.element.classList.toggle("hidden", item.hidden);
      item.element.style.transform = `translate(${Math.round(item.x)}px, ${Math.round(item.y)}px)`;
      if (!item.leader) continue;
      item.leader.classList.toggle("hidden", item.hidden);
      // From the label's side facing the object to the object
      const fromX = item.ax < item.x ? item.x : item.ax > item.x + item.w ? item.x + item.w : item.ax;
      const fromY = columns ? item.y + item.h / 2 : item.y + item.h;
      const [line, dot] = item.leader.children;
      line.setAttribute("x1", fromX);
      line.setAttribute("y1", fromY);
      line.setAttribute("x2", item.ax);
      line.setAttribute("y2", item.ay);
      dot.setAttribute("cx", item.ax);
      dot.setAttribute("cy", item.ay);
    }
  }

  _highlight() {
    if (this._box) {
      this._scene.remove(this._box);
      this._box = null;
    }
    const group = this.editing && this.selected ? this._objects.get(this.selected) : null;
    if (group) {
      this._box = new THREE.BoxHelper(group, "#ffd34d");
      this._box.userData.siteContent = true;
      this._scene.add(this._box);
    }
  }

  _groundAt(event) {
    const rect = this.getBoundingClientRect();
    const pointer = new THREE.Vector2(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
    const ray = new THREE.Raycaster();
    ray.setFromCamera(pointer, this._camera);
    return { ray, ground: ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), new THREE.Vector3()) };
  }

  _bindPointer() {
    const canvas = this._renderer.domElement;
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      this.zoom(event.deltaY < 0 ? 1.12 : 1 / 1.12);
    }, { passive: false });
    canvas.addEventListener("contextmenu", (event) => event.preventDefault());
    canvas.addEventListener("pointerdown", (event) => {
      canvas.setPointerCapture(event.pointerId);
      if (event.button === 2) {
        this._drag = { orbit: true, x: event.clientX, y: event.clientY, azimuth: this._azimuth, tilt: this._tilt };
        return;
      }
      const { ray, ground } = this._groundAt(event);
      const hit = this.editing ? ray.intersectObjects([...this._objects.values()], true)[0] : null;
      const id = hit?.object.userData.objectId ?? null;
      if (this.editing) this.dispatchEvent(new CustomEvent("select", { detail: { id } }));
      if (id && ground && event.shiftKey) {
        const group = this._objects.get(id);
        const start = Math.atan2(ground.x - group.position.x, ground.z - group.position.z) / RAD;
        this._drag = { rotate: true, id, group, start, rotation: group.userData.object.rotation ?? 0, moved: false };
      } else if (id && ground) {
        const group = this._objects.get(id);
        this._drag = { id, group, dx: group.position.x - ground.x, dz: group.position.z - ground.z, moved: false };
      } else {
        this._drag = { pan: true, x: event.clientX, y: event.clientY, target: this._target.clone() };
      }
    });
    canvas.addEventListener("pointermove", (event) => {
      const drag = this._drag;
      if (!drag) return;
      if (drag.orbit) {
        this._azimuth = drag.azimuth - (event.clientX - drag.x) * 0.4;
        this._tilt = Math.min(Math.max(drag.tilt + (event.clientY - drag.y) * 0.006, VIEW_TILT.min), VIEW_TILT.max);
        this._fit();
        return;
      }
      if (drag.rotate) {
        const { ground } = this._groundAt(event);
        if (!ground) return;
        const angle = Math.atan2(ground.x - drag.group.position.x, ground.z - drag.group.position.z) / RAD;
        // Clockwise seen from above, in steps
        const rotation = (Math.round((drag.rotation - (angle - drag.start)) / ROTATE_SNAP) * ROTATE_SNAP % 360 + 360) % 360;
        drag.group.rotation.y = -rotation * RAD;
        drag.value = rotation;
        drag.moved = true;
        this._box?.update();
        return;
      }
      if (drag.pan) {
        const scale = (this._camera.top - this._camera.bottom) / this._zoom / this.clientHeight;
        const right = new THREE.Vector3().setFromMatrixColumn(this._camera.matrixWorld, 0);
        const up = new THREE.Vector3().setFromMatrixColumn(this._camera.matrixWorld, 1);
        const move = right.multiplyScalar(-(event.clientX - drag.x) * scale).add(up.multiplyScalar((event.clientY - drag.y) * scale));
        this._target.copy(drag.target).add(new THREE.Vector3(move.x, 0, move.z));
        this._fit();
        return;
      }
      const { ground } = this._groundAt(event);
      if (!ground) return;
      const x = Math.round((ground.x + drag.dx) / SNAP) * SNAP;
      const z = Math.round((ground.z + drag.dz) / SNAP) * SNAP;
      drag.group.position.set(x, 0, z);
      drag.moved = true;
      drag.x = x;
      drag.z = z;
      this._box?.update();
    });
    const end = () => {
      const drag = this._drag;
      this._drag = null;
      if (drag?.moved && drag.rotate) this.dispatchEvent(new CustomEvent("rotate", { detail: { id: drag.id, rotation: drag.value } }));
      else if (drag?.moved) this.dispatchEvent(new CustomEvent("move", { detail: { id: drag.id, x: drag.x, z: drag.z } }));
    };
    canvas.addEventListener("pointerup", end);
    canvas.addEventListener("pointercancel", end);
  }
}

customElements.define("sf-site-scene", SfSiteScene);
