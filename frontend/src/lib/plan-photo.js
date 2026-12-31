/** A photo, scan or screenshot of a building plan made ready to lie under a floor plan: upright, of a sensible size, paper white and lines dark. */
import { t } from "./i18n.js";

// Pixels on its long side: the smallest figures of a plan stay readable
const LONGEST = 3000;
const QUALITY = 0.8;
// The light on the paper is found on a copy this long: the brightest within LAMP pixels of a place, smoothed twice over SOFT
const SMALL = 250;
const LAMP = 12;
const SOFT = 5;
// Paper is never darker than this; what is, is a table under it
const DIMMEST = 70;
// Of the paper's light: up to where a line counts as black, and how much further up it is all paper
const INK = 0.25;
const SPAN = 0.62;
const STRIP = 256;
// Smaller copies of a picture, each half as long as the one before, down to this many pixels
const SMALLEST = 300;

/** A picture from an address, decoded: only then its size is known and it can be drawn. */
export const picture = (src) => {
  const image = new Image();
  image.src = src;
  return image.decode().then(() => image);
};

/** Smaller copies of a decoded picture to show it from afar: [{src, width}], the largest first. */
export async function copies(image) {
  const found = [];
  let [from, width, height] = [image, image.naturalWidth, image.naturalHeight];
  while (Math.max(width, height) / 2 >= SMALLEST) {
    const small = canvas(width / 2, height / 2);
    const context = small.getContext("2d");
    context.imageSmoothingQuality = "high";
    context.drawImage(from, 0, 0, small.width, small.height);
    const blob = await new Promise((resolve) => { small.toBlob(resolve, "image/jpeg", QUALITY); });
    if (from !== image) from.width = 0;
    if (!blob) break;
    [from, width, height] = [small, small.width, small.height];
    found.push({ src: URL.createObjectURL(blob), width });
  }
  if (from !== image) from.width = 0;
  return found;
}

/** The copy of a picture for a scale (how large one of its pixels is on the page): shown much smaller than it is, thin lines would be left out. */
export const fitting = ({ src, width, smaller }, scale) => smaller.findLast((copy) => copy.width >= width * scale * window.devicePixelRatio)?.src ?? src;

/** Along the rows or columns of a small picture: for each place what `take` makes of those within reach. */
function swept(values, width, height, take) {
  const across = new Float32Array(values.length);
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) across[y * width + x] = take((by) => values[y * width + Math.min(Math.max(x + by, 0), width - 1)]);
  const out = new Float32Array(values.length);
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) out[y * width + x] = take((by) => across[Math.min(Math.max(y + by, 0), height - 1) * width + x]);
  return out;
}

const brightest = (at) => {
  let most = 0;
  for (let by = -LAMP; by <= LAMP; by++) most = Math.max(most, at(by));
  return most;
};
const smooth = (at) => {
  let sum = 0;
  for (let by = -SOFT; by <= SOFT; by++) sum += at(by);
  return sum / (2 * SOFT + 1);
};

const canvas = (width, height) => Object.assign(document.createElement("canvas"), { width: Math.max(1, Math.round(width)), height: Math.max(1, Math.round(height)) });

/** Measures every place against the paper round it: shadows, a yellow lamp and grey paper are gone, colours and lines stay. */
function evened(whole) {
  const scale = SMALL / Math.max(whole.width, whole.height);
  const small = canvas(whole.width * scale, whole.height * scale);
  const context = small.getContext("2d", { willReadFrequently: true });
  context.drawImage(whole, 0, 0, small.width, small.height);
  const light = context.getImageData(0, 0, small.width, small.height);
  for (let colour = 0; colour < 3; colour++) {
    let values = new Float32Array(small.width * small.height).map((_, index) => light.data[index * 4 + colour]);
    for (const take of [brightest, smooth, smooth]) values = swept(values, small.width, small.height, take);
    values.forEach((value, index) => { light.data[index * 4 + colour] = value; });
  }
  context.putImageData(light, 0, 0);
  const paper = canvas(whole.width, STRIP);
  const [from, over] = [whole.getContext("2d", { willReadFrequently: true }), paper.getContext("2d", { willReadFrequently: true })];
  // In strips: all at once would take a phone's memory twice
  for (let top = 0; top < whole.height; top += STRIP) {
    const high = Math.min(STRIP, whole.height - top);
    over.drawImage(small, 0, -top, whole.width, whole.height);
    const [pixels, white] = [from.getImageData(0, top, whole.width, high), over.getImageData(0, 0, whole.width, high).data];
    const { data } = pixels;
    for (let at = 0; at < data.length; at += 4) {
      for (let colour = at; colour < at + 3; colour++) data[colour] = ((data[colour] / Math.max(white[colour], DIMMEST) - INK) / SPAN) * 255;
    }
    from.putImageData(pixels, 0, top);
  }
  // Phones give the memory of a canvas back only when it is emptied
  small.width = 0;
  paper.width = 0;
}

/** Why a file the browser cannot show is none, in words for the user. */
async function unreadable(file) {
  const start = String.fromCharCode(...new Uint8Array(await file.slice(0, 12).arrayBuffer()));
  if (start.startsWith("%PDF")) return t("Ein PDF lässt sich hier nicht öffnen. Vergrößere darin eine Etage, mach ein Bildschirmfoto davon und nimm das.");
  if (/^.{4}ftyp(hei|hev|mif1|msf1)/s.test(start)) return t("Dieses Fotoformat (HEIC) kann der Browser nicht lesen. Mach ein Bildschirmfoto davon und nimm das.");
  return t("Dieses Bild kann der Browser nicht öffnen.");
}

/** The file as a JPEG to keep: what the phone wrote into it, where and when it was taken, is gone. Throws in words for the user. */
export async function prepared(file) {
  const src = URL.createObjectURL(file);
  try {
    const image = await picture(src).catch(async () => { throw new Error(await unreadable(file)); });
    const scale = Math.min(1, LONGEST / Math.max(image.naturalWidth, image.naturalHeight));
    const whole = canvas(image.naturalWidth * scale, image.naturalHeight * scale);
    const context = whole.getContext("2d", { willReadFrequently: true });
    // Screenshots may have see-through parts, which a JPEG would turn black
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, whole.width, whole.height);
    context.imageSmoothingQuality = "high";
    context.drawImage(image, 0, 0, whole.width, whole.height);
    evened(whole);
    const blob = await new Promise((resolve) => { whole.toBlob(resolve, "image/jpeg", QUALITY); });
    whole.width = 0;
    if (!blob) throw new Error(t("Dieses Bild kann der Browser nicht öffnen."));
    return blob;
  } finally {
    URL.revokeObjectURL(src);
  }
}

/** The first picture among dropped or pasted files, or a PDF to say what to do with it; null for none. */
export function pictureIn(transfer) {
  const files = [...(transfer?.files ?? [])];
  return files.find((file) => file.type.startsWith("image/")) ?? files.find((file) => file.type === "application/pdf") ?? null;
}
