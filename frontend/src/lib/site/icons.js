/**
 * Symbols of the property editor: the kinds of objects, the tools and the sections of the inspector.
 * Drawn for Sunflow on a 24 grid as outlines with a soft tint (class "f") of the colour they stand in.
 */
import { html, unsafeSVG } from "../../../vendor/lit-all.min.js";

// A soft fill in the icon's own colour
const F = 'fill="currentColor" fill-opacity="0.16"';

const ICONS = {
  // Objects
  building: `<path ${F} d="M5.5 10.2v9.3h13v-9.3L12 4.8z"/><path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v9.5h13V10"/><path d="M10 19.5v-5h4v5"/>`,
  garage: `<path ${F} d="M4.5 9.5v10h15v-10L12 5.5z"/><path d="M3 10 12 5l9 5"/><path d="M4.5 9.5v10h15v-10"/><path d="M7.5 19.5V13h9v6.5"/><path d="M7.5 16.2h9"/>`,
  carport: `<path ${F} d="M3 8.5 21 6v2.5L3 11z"/><path d="M3 8.5 21 6v2.5L3 11z"/><path d="M5.5 11v8.5M18.5 8.8V19.5"/><path d="M8.5 19.5v-2.2l1.2-2.3h4.6l1.2 2.3v2.2z"/>`,
  balcony: `<path d="M4 4.5v15M4 12h16v2.5H4"/><path ${F} d="M4 12h16v2.5H4z"/><path d="M6 12V7.5h14V12M9 7.5V12M12 7.5V12M15 7.5V12M18 7.5V12"/>`,
  awning: `<path d="M4 4v16"/><path ${F} d="M4 6h1l15 5.5v1.5H4z"/><path d="M5 6 20 11.5v1.5M4 13h16M8 13v2M12 13v2M16 13v2M20 13v2"/>`,
  heat_pump: `<path ${F} d="M3.5 6.5h17v11h-17z"/><path d="M3.5 6.5h17v11h-17z"/><circle cx="10" cy="12" r="3.6"/><path d="M10 12 8 9.6M10 12l2.9.9M10 12l-.9 2.9M16.5 9h2M16.5 11.5h2M16.5 14h2M6 17.5v2M18 17.5v2"/>`,
  shed: `<path ${F} d="M4.5 9.8 19.5 6v13.5h-15z"/><path d="M3 10.2 21 5.6"/><path d="M4.5 9.8v9.7h15V6"/><path d="M10 19.5v-6h4v6"/>`,
  neighbour: `<path ${F} d="M4 12.5v7h8v-7L8 9z"/><path d="M2.5 13 8 8.5l5.5 4.5"/><path d="M4 12v7.5h8V12"/><path d="M13 9.5 17 6.5l4.5 3.5"/><path d="M19.5 9v10.5H15"/>`,
  obstacle: `<path ${F} d="M12 3.5 20 8v8l-8 4.5L4 16V8z"/><path d="M12 3.5 20 8v8l-8 4.5L4 16V8z"/><path d="M4 8l8 4.5L20 8M12 12.5v8"/>`,
  battery: `<rect ${F} x="6" y="6" width="12" height="14.5" rx="2"/><rect x="6" y="6" width="12" height="14.5" rx="2"/><path d="M10 3.5h4"/><path d="M12.7 9.5 10 13.5h4l-2.7 4"/>`,
  wallbox: `<rect ${F} x="7" y="3.5" width="10" height="12" rx="2"/><rect x="7" y="3.5" width="10" height="12" rx="2"/><path d="M12.6 6.5 10.6 9.6h2.8l-2 3"/><path d="M12 15.5v2a3 3 0 0 0 3 3h2.5"/>`,
  inverter: `<rect ${F} x="5" y="3.5" width="14" height="17" rx="2"/><rect x="5" y="3.5" width="14" height="17" rx="2"/><path d="M8.5 9.5c1-2 2-2 3 0s2 2 3 0"/><path d="M8.5 15h7"/>`,
  grid: `<path ${F} d="M9 21 12 4l3 17z"/><path d="M9 21 12 4l3 17"/><path d="M6.5 8.5h11M8 13h8M9.7 17h4.6"/><path d="M6.5 8.5v2M17.5 8.5v2"/>`,
  consumer: `<path ${F} d="M6.5 8h11v3.5a5.5 5.5 0 0 1-11 0z"/><path d="M9 3.5V8M15 3.5V8"/><path d="M6.5 8h11v3.5a5.5 5.5 0 0 1-11 0z"/><path d="M12 17v3.5"/>`,
  tree: `<circle ${F} cx="12" cy="9.5" r="6"/><circle cx="12" cy="9.5" r="6"/><path d="M12 12v9M12 17l2.6-2.6M9 21h6"/>`,
  conifer: `<path ${F} d="M12 3 7.5 9.5H10L6 15.5h12l-4-6h2.5z"/><path d="M12 3 7.5 9.5H10L6 15.5h12l-4-6h2.5z"/><path d="M12 15.5V21M9.5 21h5"/>`,
  fence: `<path ${F} d="M4 20V8l2-2.5L8 8v12zM10 20V8l2-2.5L14 8v12zM16 20V8l2-2.5L20 8v12z"/><path d="M4 20V8l2-2.5L8 8v12M10 20V8l2-2.5L14 8v12M16 20V8l2-2.5L20 8v12"/><path d="M2.5 11.5h19M2.5 16.5h19"/>`,
  pvfence: `<path ${F} d="M4 7h16v10H4z"/><path d="M4 4.5V20M20 4.5V20"/><path d="M4 7h16v10H4M9.3 7v10M14.7 7v10M4 12h16"/>`,
  hedge: `<path ${F} d="M4 20v-7a3 3 0 0 1 4.5-2.6 3.5 3.5 0 0 1 7 0A3 3 0 0 1 20 13v7z"/><path d="M4 20v-7a3 3 0 0 1 4.5-2.6 3.5 3.5 0 0 1 7 0A3 3 0 0 1 20 13v7"/><path d="M2.5 20h19"/>`,
  path: `<path ${F} d="M7 21c0-6 5-6 5-10S9 7 9 3h6c0 4 4 4 4 8s-5 5-5 10z"/><path d="M7 21c0-6 5-6 5-10S9 7 9 3M14 21c0-5 5-6 5-10s-4-4-4-8"/>`,
  terrace: `<path ${F} d="M4.5 7h15l2 11.5h-19z"/><path d="M4.5 7h15l2 11.5h-19z"/><path d="M9 7 7.8 18.5M15 7l1.2 11.5M12 7v11.5"/>`,
  pond: `<ellipse ${F} cx="12" cy="13" rx="9" ry="5.5"/><ellipse cx="12" cy="13" rx="9" ry="5.5"/><path d="M7.5 12.5c1.5-1.2 3-1.2 4.5 0s3 1.2 4.5 0"/>`,
  bed: `<path ${F} d="M12 13c-3 0-4.5-2-4.5-5.2L9.8 9.3 12 5.5l2.2 3.8 2.3-1.5C16.5 11 15 13 12 13z"/><path d="M12 13c-3 0-4.5-2-4.5-5.2L9.8 9.3 12 5.5l2.2 3.8 2.3-1.5C16.5 11 15 13 12 13z"/><path d="M12 13v8M12 18.5c-2.2 0-3.7-1-4.2-3M12 18.5c2.2 0 3.7-1 4.2-3"/>`,
  street: `<path ${F} d="M7.5 3h9l3.5 18H4z"/><path d="M7.5 3 4 21M16.5 3 20 21"/><path d="M12 4.5v2.8M12 10.5v3M12 17v3.5"/>`,
  stairs: `<path ${F} d="M3 20v-4h4.5v-4H12V8h4.5V4H21v16z"/><path d="M3 16h4.5v-4H12V8h4.5V4H21"/><path d="M3 20h18"/>`,
  ramp: `<path ${F} d="M3 20 21 9v11z"/><path d="M3 20 21 9v11z"/><path d="M9 13.2l3.2-2M12.2 11.2l-.4 2.4M12.2 11.2l-2.4-.3"/>`,
  levels: `<path ${F} d="M3 20v-3h6v-5h6V7h6v13z"/><path d="M3 17h6v-5h6V7h6"/><path d="M3 20h18"/>`,
  pin: `<path ${F} d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z"/><path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>`,
  // Tools
  play: `<path ${F} d="M7 4.5v15l12-7.5z"/><path d="M7 4.5v15l12-7.5z"/>`,
  pause: `<rect ${F} x="6" y="5" width="4" height="14" rx="1"/><rect x="6" y="5" width="4" height="14" rx="1"/><rect ${F} x="14" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/>`,
  shade: `<circle cx="7" cy="7" r="3"/><path d="M7 1.5V3M7 11v1.5M1.5 7H3M11 7h1.5M3.1 3.1l1.1 1.1M3.1 10.9l1.1-1.1M9.8 4.2l1.1-1.1"/><path ${F} d="M9 21l2.5-8h10L19 21z"/><path d="M9 21l2.5-8h10L19 21z"/><path fill="currentColor" fill-opacity="0.6" stroke="none" d="M15 13h6.5L19 21h-6.5z"/>`,
  leaders: `<rect ${F} x="3" y="4" width="9" height="6" rx="1.5"/><rect x="3" y="4" width="9" height="6" rx="1.5"/><path d="M12 7l5.5 9" stroke-dasharray="2 2"/><circle cx="18.5" cy="17.5" r="2.2" fill="currentColor"/>`,
  undo: `<path d="M8.5 5 4 9.5 8.5 14"/><path d="M4 9.5h10a5.5 5.5 0 0 1 0 11h-4"/>`,
  redo: `<path d="M15.5 5 20 9.5 15.5 14"/><path d="M20 9.5H10a5.5 5.5 0 0 0 0 11h4"/>`,
  turnLeft: `<path d="M4 12a8 8 0 1 0 2.6-5.9"/><path d="M4 3.5v5h5"/>`,
  turnRight: `<path d="M20 12a8 8 0 1 1-2.6-5.9"/><path d="M20 3.5v5h-5"/>`,
  zoomIn: `<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 21 21M10.5 7.5v6M7.5 10.5h6"/>`,
  zoomOut: `<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 21 21M7.5 10.5h6"/>`,
  expand: `<path d="M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7"/>`,
  shrink: `<path d="M19.5 10H14V4.5M14 10l6.5-6.5M4.5 14H10v5.5M10 14l-6.5 6.5"/>`,
  fit: `<path d="M4 9V5a1 1 0 0 1 1-1h4M15 4h4a1 1 0 0 1 1 1v4M20 15v4a1 1 0 0 1-1 1h-4M9 20H5a1 1 0 0 1-1-1v-4"/><rect ${F} x="8.5" y="8.5" width="7" height="7" rx="1"/>`,
  wallsLow: `<path ${F} d="M4 12.5 12 8l8 4.5-8 4.5z"/><path d="M4 12.5 12 8l8 4.5-8 4.5zM4 12.5v3l8 4.5 8-4.5v-3M12 17v3"/>`,
  wallsFull: `<path ${F} d="M4 8v8l8 4.5L20 16V8l-8 4.5z"/><path d="M4 8l8-4.5L20 8l-8 4.5zM4 8v8l8 4.5 8-4.5V8M12 12.5v8"/>`,
  floorPlan: `<path ${F} d="M7 7h13v13H7z"/><path d="M13 20H7V7h13v13h-2M18 20a5 5 0 0 0-5-5v5M3.5 7v13M2 7h3M2 20h3M7 3.5h13M7 2v3M20 2v3"/>`,
  plan: `<rect ${F} x="4" y="4" width="16" height="16" rx="1.5"/><rect x="4" y="4" width="16" height="16" rx="1.5"/><path d="M4 10.5h9M13 4v9.5M13 17v3"/>`,
  cube: `<path ${F} d="M12 3.5 20 8v8l-8 4.5L4 16V8z"/><path d="M12 3.5 20 8v8l-8 4.5L4 16V8z"/><path d="M4 8l8 4.5L20 8M12 12.5v8"/>`,
  measures: `<path d="M3 8v8M21 8v8M3 12h18M6 9.5 3.5 12 6 14.5M18 9.5l2.5 2.5-2.5 2.5"/>`,
  areaRuler: `<path ${F} d="M5.5 6 18 5l1.5 13.5-13 0z"/><path d="M5.5 6 18 5l1.5 13.5-13 0z"/><circle cx="5.5" cy="6" r="1.8"/><circle cx="18" cy="5" r="1.8"/><circle cx="19.5" cy="18.5" r="1.8"/><circle cx="6.5" cy="18.5" r="1.8"/>`,
  ruler: `<path d="M3 16.5 16.5 3 21 7.5 7.5 21z"/><path d="M7 12.5l1.8 1.8M9.5 10l2.6 2.6M12 7.5l1.8 1.8M14.5 5l2.6 2.6"/>`,
  gridLines: `<path d="M4 4h16v16H4zM4 9.3h16M4 14.7h16M9.3 4v16M14.7 4v16"/>`,
  sun: `<circle ${F} cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="4"/><path d="M12 2.5V5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8"/>`,
  duplicate: `<rect ${F} x="8.5" y="8.5" width="11.5" height="11.5" rx="2"/><rect x="8.5" y="8.5" width="11.5" height="11.5" rx="2"/><path d="M15.5 8.5V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7.5a2 2 0 0 0 2 2h2.5"/>`,
  trash: `<path ${F} d="M6.5 7l1 13h9l1-13z"/><path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5"/>`,
  plus: `<path d="M12 5v14M5 12h14"/>`,
  close: `<path d="M6 6l12 12M18 6 6 18"/>`,
  more: `<circle cx="5.5" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="18.5" cy="12" r="1.3"/>`,
  check: `<path d="M5 12.5l4.5 4.5L19 7.5"/>`,
  pencil: `<path ${F} d="M4 20l1-4.5L16.5 4a2.1 2.1 0 0 1 3 3L8 18.5z"/><path d="M4 20l1-4.5L16.5 4a2.1 2.1 0 0 1 3 3L8 18.5zM14.5 6l3 3"/>`,
  save: `<path ${F} d="M5 4h11l4 4v11a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/><path d="M5 4h11l4 4v11a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/><path d="M8 4v5h7V4M8 20v-6h8v6"/>`,
  history: `<path d="M4 12a8 8 0 1 0 2.6-5.9"/><path d="M4 3.5v5h5M12 8v4.5l3 2"/>`,
  layers: `<path ${F} d="M12 4 3.5 8.5 12 13l8.5-4.5z"/><path d="M12 4 3.5 8.5 12 13l8.5-4.5z"/><path d="M3.5 12.5 12 17l8.5-4.5M3.5 16.5 12 21l8.5-4.5"/>`,
  templates: `<rect ${F} x="4" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>`,
  chevron: `<path d="M6 9l6 6 6-6"/>`,
  // The floor plan and its tools
  rooms: `<rect ${F} x="4" y="4" width="16" height="16" rx="1"/><path d="M4 4h16v16H4zM12 4v5M12 13v7M4 13h8M12 9h3M18.5 9H20"/>`,
  pointer: `<path ${F} d="M6 4l12 7-5.2 1.4L10 17.5z"/><path d="M6 4l12 7-5.2 1.4L10 17.5zM12.8 12.4l4 5.6"/>`,
  wallTool: `<rect x="4" y="4" width="16" height="16" rx="1"/><path d="M12 4v16" stroke-width="3.4"/>`,
  doorTool: `<path d="M3 17h4M17 17h4" stroke-width="3"/><path d="M7 17V7"/><path d="M7 7a10 10 0 0 1 10 10" stroke-dasharray="2.5 2.5"/>`,
  picture: `<rect ${F} x="3.5" y="5" width="17" height="14" rx="1.5"/><rect x="3.5" y="5" width="17" height="14" rx="1.5"/><circle cx="8.5" cy="10" r="1.6"/><path d="M4 17.5l5-4.5 3.5 3 3-2.5 4.5 4"/>`,
  eye: `<path d="M2.5 12S6 5.8 12 5.8 21.5 12 21.5 12 18 18.2 12 18.2 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>`,
  mirror: `<path d="M12 4v16" stroke-dasharray="2.5 2.5"/><path ${F} d="M9 7v10H3.5z"/><path d="M9 7v10H3.5zM15 7v10h5.5z"/>`,
  swap: `<path d="M8 20V5M4.5 8.5 8 5l3.5 3.5M16 4v15M12.5 15.5 16 19l3.5-3.5"/>`,
  splitX: `<rect x="4" y="5" width="16" height="14" rx="1"/><path d="M12 5v14" stroke-width="2.8"/>`,
  unwalled: `<path d="M12 5H4v14h8M12 5h8v14h-8"/><path d="M12 8v8" stroke-dasharray="1.5 3"/>`,
  splitY: `<rect x="4" y="5" width="16" height="14" rx="1"/><path d="M4 12h16" stroke-width="2.8"/>`,
  // Sections of the inspector
  move: `<path d="M12 3v18M3 12h18M9.5 5.5 12 3l2.5 2.5M9.5 18.5 12 21l2.5-2.5M5.5 9.5 3 12l2.5 2.5M18.5 9.5 21 12l-2.5 2.5"/>`,
  roof: `<path ${F} d="M3 14 12 6l9 8z"/><path d="M3 14 12 6l9 8M7 14l5-4.5 5 4.5"/><path d="M5.5 14v5.5h13V14"/>`,
  style: `<path ${F} d="M12 3.5a8.5 8.5 0 1 0 0 17c1.4 0 2-.9 2-1.8 0-1.6-1.2-1.7-1.2-3 0-1 .8-1.7 1.9-1.7h2a3.8 3.8 0 0 0 3.8-3.8C20.5 6.4 16.7 3.5 12 3.5z"/><path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.4 0 2-.9 2-1.8 0-1.6-1.2-1.7-1.2-3 0-1 .8-1.7 1.9-1.7h2a3.8 3.8 0 0 0 3.8-3.8C20.5 6.4 16.7 3.5 12 3.5z"/><circle cx="8" cy="11" r="1" fill="currentColor"/><circle cx="11.5" cy="7.5" r="1" fill="currentColor"/><circle cx="15.8" cy="8.8" r="1" fill="currentColor"/>`,
  pv: `<path ${F} d="M5 5h14l2 14H3z"/><path d="M5 5h14l2 14H3zM9.7 5 8.6 19M14.3 5l1.1 14M4 12h16"/>`,
  wing: `<path ${F} d="M4 4h9v7h7v9H4z"/><path d="M4 4h9v7h7v9H4z"/><path d="M4 11h9" stroke-dasharray="2 2.5"/>`,
  dormer: `<path ${F} d="M9 18v-4.5l3-2.3 3 2.3V18z"/><path d="M3 18 12 7l9 11"/><path d="M9 18v-4.5h6V18M8 14l4-3 4 3"/>`,
  window: `<rect ${F} x="5" y="4" width="14" height="16" rx="1.5"/><rect x="5" y="4" width="14" height="16" rx="1.5"/><path d="M12 4v16M5 12h14"/>`,
  tag: `<path ${F} d="M3.5 12.5V5A1.5 1.5 0 0 1 5 3.5h7.5L21 12l-8.5 8.5z"/><path d="M3.5 12.5V5A1.5 1.5 0 0 1 5 3.5h7.5L21 12l-8.5 8.5z"/><circle cx="8" cy="8" r="1.3"/>`,
  code: `<path d="M8.5 7 3.5 12l5 5M15.5 7l5 5-5 5M13.5 5l-3 14"/>`,
  terrain: `<path ${F} d="M3 19.5 21 8v11.5z"/><path d="M3 19.5 21 8v11.5z"/><path d="M7 12.5l3-2"/>`,
  outline: `<path ${F} d="M5 6.5 14 4l6 6-3 9.5-10 .5z"/><path d="M5 6.5 14 4l6 6-3 9.5-10 .5z"/><circle cx="5" cy="6.5" r="1.4" fill="currentColor"/><circle cx="14" cy="4" r="1.4" fill="currentColor"/><circle cx="20" cy="10" r="1.4" fill="currentColor"/><circle cx="17" cy="19.5" r="1.4" fill="currentColor"/><circle cx="7" cy="20" r="1.4" fill="currentColor"/>`,
  compass: `<circle ${F} cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="8.5"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>`,
  bolt: `<path ${F} d="M13.5 3 5.5 13.5h5.5L10 21l8.5-10.5H13z"/><path d="M13.5 3 5.5 13.5h5.5L10 21l8.5-10.5H13z"/>`,
  info: `<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.5v.5"/>`,
  // Choices drawn instead of named
  roofGable: `<path ${F} d="M5.5 11.5V19h13v-7.5L12 5.5z"/><path d="M3 13 12 5l9 8M5.5 11.5V19h13v-7.5"/>`,
  roofHip: `<path ${F} d="M5.5 13v6h13v-6L17 6H7z"/><path d="M3 13 7 6h10l4 7M5.5 13v6h13v-6"/>`,
  roofShed: `<path ${F} d="M5.5 11.2V19h13V6.9z"/><path d="M3 12 21 6M5.5 11.2V19h13V6.9"/>`,
  roofFlat: `<path ${F} d="M5.5 8v11h13V8z"/><path d="M3 8h18M5.5 8v11h13V8"/>`,
  ridgeWidth: `<rect ${F} x="4" y="6" width="16" height="12" rx="1"/><rect x="4" y="6" width="16" height="12" rx="1"/><path d="M4 12h16" stroke-width="2.6"/>`,
  ridgeDepth: `<rect ${F} x="4" y="6" width="16" height="12" rx="1"/><rect x="4" y="6" width="16" height="12" rx="1"/><path d="M12 6v12" stroke-width="2.6"/>`,
  portrait: `<rect ${F} x="8" y="4" width="8" height="16" rx="1"/><rect x="8" y="4" width="8" height="16" rx="1"/><path d="M8 9.3h8M8 14.7h8M12 4v16"/>`,
  landscape: `<rect ${F} x="4" y="8" width="16" height="8" rx="1"/><rect x="4" y="8" width="16" height="8" rx="1"/><path d="M9.3 8v8M14.7 8v8M4 12h16"/>`,
  rectangle: `<rect ${F} x="4" y="6.5" width="16" height="11" rx="1"/><rect x="4" y="6.5" width="16" height="11" rx="1"/>`,
  ellipse: `<ellipse ${F} cx="12" cy="12" rx="8.5" ry="6"/><ellipse cx="12" cy="12" rx="8.5" ry="6"/>`,
};

/** The names of all symbols (for the overview in tests and docs). */
export const ICON_NAMES = Object.keys(ICONS);

/** A symbol as an SVG of a size in pixels, in the text's colour. */
export function icon(name, size = 20) {
  return html`<svg class="icon" width=${size} height=${size} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"
    stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${unsafeSVG(ICONS[name] ?? ICONS.cube)}</svg>`;
}

/** The symbol of a scene object by its kind and settings. */
export function objectIcon(object) {
  if (object.kind === "tree") return object.type === "conifer" ? "conifer" : "tree";
  if (object.kind === "fence") return object.style === "pv" ? "pvfence" : object.style === "hedge" || object.style === "planted" ? "hedge" : "fence";
  if (object.kind === "path") {
    // An area with its own slope or height first, then by its cover
    if (object.shape !== "line" && (object.slope ?? null) !== null) return "terrain";
    if (object.shape !== "line" && object.height) return "levels";
    return { water: "pond", bed: "bed", wood: "terrace", stone: "terrace" }[object.material] ?? "path";
  }
  if (object.kind === "stairs") return object.form === "ramp" ? "ramp" : "stairs";
  if (object.kind === "obstacle") return object.shape === "house" ? "neighbour" : "obstacle";
  if (object.kind === "consumer" && object.figure === "heat_pump") return "heat_pump";
  return ICONS[object.kind] ? object.kind : "cube";
}
