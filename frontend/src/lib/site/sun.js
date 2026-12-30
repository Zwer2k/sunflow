/**
 * Where the sun stands, and the light and sky that go with it, for the property scene.
 * The same approximation as the backend (planning/sun.py): a degree or so is plenty for light and shadows.
 */

const RAD = Math.PI / 180;

/** Elevation and azimuth (° from north, clockwise) of the sun at a moment and place. */
export function sunPosition(moment, latitude, longitude) {
  const start = Date.UTC(moment.getUTCFullYear(), 0, 1);
  const hours = moment.getUTCHours() + moment.getUTCMinutes() / 60 + moment.getUTCSeconds() / 3600;
  const day = Math.floor((moment.getTime() - start) / 86_400_000);
  const gamma = ((2 * Math.PI) / 365) * (day + (hours - 12) / 24);
  const equationOfTime = 229.18 * (0.000075 + 0.001868 * Math.cos(gamma) - 0.032077 * Math.sin(gamma)
    - 0.014615 * Math.cos(2 * gamma) - 0.040849 * Math.sin(2 * gamma));
  const declination = 0.006918 - 0.399912 * Math.cos(gamma) + 0.070257 * Math.sin(gamma)
    - 0.006758 * Math.cos(2 * gamma) + 0.000907 * Math.sin(2 * gamma)
    - 0.002697 * Math.cos(3 * gamma) + 0.00148 * Math.sin(3 * gamma);
  const solarMinutes = hours * 60 + equationOfTime + 4 * longitude;
  const hourAngle = (solarMinutes / 4 - 180) * RAD;
  const lat = latitude * RAD;
  const cosZenith = Math.sin(lat) * Math.sin(declination) + Math.cos(lat) * Math.cos(declination) * Math.cos(hourAngle);
  const zenith = Math.acos(Math.min(Math.max(cosZenith, -1), 1));
  const azimuth = Math.atan2(
    Math.sin(hourAngle),
    Math.cos(hourAngle) * Math.sin(lat) - Math.tan(declination) * Math.cos(lat),
  ) / RAD;
  return { elevation: 90 - zenith / RAD, azimuth: (azimuth + 180 + 360) % 360 };
}

const mix = (a, b, f) => a.map((v, i) => Math.round(v + (b[i] - v) * f));
const rgb = (c) => `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
const smooth = (edge0, edge1, x) => {
  const f = Math.min(Math.max((x - edge0) / (edge1 - edge0), 0), 1);
  return f * f * (3 - 2 * f);
};

// Sky at the top and at the horizon: night, dawn or dusk glow, day
const NIGHT = [[9, 14, 32], [20, 28, 58]];
const DAY = [[86, 150, 214], [178, 214, 238]];
const MORNING = [[60, 70, 120], [236, 150, 170]];
const EVENING = [[54, 58, 108], [240, 150, 90]];

/**
 * Light of the scene by the sun's elevation (and morning or evening by its azimuth): day 0..1
 * (0 night, 1 full day), the sky's colours, how strongly windows glow, how many stars show.
 */
export function daylight(sun) {
  const day = smooth(-6, 8, sun.elevation);
  // Glow around sunrise and sunset, strongest at the horizon
  const glow = Math.max(0, 1 - Math.abs(sun.elevation - 1) / 9) * (sun.elevation > -8 ? 1 : 0);
  const dusk = sun.azimuth > 180 ? EVENING : MORNING;
  let top = mix(NIGHT[0], DAY[0], day);
  let horizon = mix(NIGHT[1], DAY[1], day);
  top = mix(top, dusk[0], glow * 0.5);
  horizon = mix(horizon, dusk[1], glow * 0.8);
  return {
    day,
    glow,
    sky: { top: rgb(top), horizon: rgb(horizon) },
    stars: 1 - smooth(-10, -2, sun.elevation),
    windows: 1 - smooth(-4, 6, sun.elevation),
  };
}

/** A direction in the scene (x right, z towards the viewer) for a compass azimuth, with the scene's north. */
export function sceneDirection(azimuth, north) {
  const d = (azimuth - north) * RAD;
  return { x: Math.sin(d), z: -Math.cos(d) };
}

/** When the sun rises and sets on the day of a moment at a place (to five minutes); null for one that does not happen that day. */
export function sunTimes(moment, latitude, longitude) {
  const day = new Date(moment);
  day.setHours(0, 0, 0, 0);
  let rise = null;
  let set = null;
  let before = sunPosition(day, latitude, longitude).elevation;
  for (let minute = 5; minute <= 1440; minute += 5) {
    const time = new Date(day.getTime() + minute * 60_000);
    const { elevation } = sunPosition(time, latitude, longitude);
    if (before <= 0 && elevation > 0 && !rise) rise = time;
    if (before > 0 && elevation <= 0) set = time;
    before = elevation;
  }
  return { rise, set };
}

/** Season by month and hemisphere: "winter", "spring", "summer" or "autumn". */
export function season(moment, latitude) {
  const month = (moment.getMonth() + (latitude < 0 ? 6 : 0)) % 12;
  return ["winter", "winter", "spring", "spring", "spring", "summer", "summer", "summer", "autumn", "autumn", "autumn", "winter"][month];
}

/**
 * Where the moon stands and how much of it is lit, to a degree or two: elevation, azimuth (° from north,
 * clockwise), lit share 0..1 and whether it waxes. From the moon's mean orbit with its largest terms.
 */
export function moonPosition(moment, latitude, longitude) {
  const d = moment.getTime() / 86_400_000 - 10_957.5;
  const ecliptic = 23.4397 * RAD;
  const lon = (218.316 + 13.176396 * d) * RAD + 6.289 * RAD * Math.sin((134.963 + 13.064993 * d) * RAD);
  const lat = 5.128 * RAD * Math.sin((93.272 + 13.22935 * d) * RAD);
  const rightAscension = Math.atan2(Math.sin(lon) * Math.cos(ecliptic) - Math.tan(lat) * Math.sin(ecliptic), Math.cos(lon));
  const declination = Math.asin(Math.sin(lat) * Math.cos(ecliptic) + Math.cos(lat) * Math.sin(ecliptic) * Math.sin(lon));
  const hourAngle = (280.16 + 360.9856235 * d + longitude) * RAD - rightAscension;
  const phi = latitude * RAD;
  const elevation = Math.asin(Math.sin(phi) * Math.sin(declination) + Math.cos(phi) * Math.cos(declination) * Math.cos(hourAngle));
  const azimuth = Math.atan2(Math.sin(hourAngle), Math.cos(hourAngle) * Math.sin(phi) - Math.tan(declination) * Math.cos(phi));
  // The sun's ecliptic longitude gives the moon's distance from it, and so its phase
  const anomaly = (357.5291 + 0.98560028 * d) * RAD;
  const sun = anomaly + (1.9148 * Math.sin(anomaly) + 0.02 * Math.sin(2 * anomaly)) * RAD + (102.9372 + 180) * RAD;
  const elongation = lon - sun;
  return {
    elevation: elevation / RAD,
    azimuth: (azimuth / RAD + 180 + 360) % 360,
    lit: (1 - Math.cos(elongation)) / 2,
    waxing: Math.sin(elongation) > 0,
  };
}
