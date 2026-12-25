// The board's mascots: one small pixel-art animal per board member, drawn by us (original art,
// not another company's mascot). Each is a 16 x 16 grid of letters; each letter is a colour in
// that sprite's palette and "." is see-through. Symmetric sprites list only the left 8 columns
// and are mirrored. The grids are turned into SVG rectangles once, when this file is loaded, so
// showing a sprite costs no network request and no work per render (CLAUDE.md rule 34).

export type SpritePixel = { x: number; y: number; w: number; fill: string };

export type Sprite = {
  animal: string; // what it is, for screen readers
  pixels: SpritePixel[];
};

const LINE = "var(--sprite-line)"; // outlines and eyes; defined in globals.css for both themes

type Drawing = {
  animal: string;
  palette: Record<string, string>;
  rows: string[];
  mirrored?: boolean; // rows hold the left half only
};

// Owl with ear tufts and big eyes: the Strategist, who plans the session.
const OWL: Drawing = {
  animal: "owl",
  palette: { k: LINE, e: LINE, b: "#8b5a2b", l: "#ecd2a6", w: "#ffffff", o: "#f08a24" },
  mirrored: true,
  rows: [
    "..k.....",
    ".kbk....",
    ".kbbkkkk",
    ".kbbbbbb",
    "kbwwwwbb",
    "kbweewbb",
    "kbweewbo",
    "kbwwwwbo",
    "kbbbbbbb",
    "kbblllll",
    "kbbllbll",
    "kbblllll",
    ".kbbllll",
    "..kbbbbb",
    "...kkokk",
    "....oo..",
  ],
};

// Peacock with its fan open: the CMO, who handles marketing.
const PEACOCK: Drawing = {
  animal: "peacock",
  palette: {
    k: LINE, e: LINE, g: "#2f8f3a", t: "#14a89c", y: "#f2c200",
    n: "#2563eb", d: "#1e3a8a", o: "#f0a020",
  },
  mirrored: true,
  rows: [
    "...gt..k",
    "..gynt..",
    ".gttttkk",
    "gynttken",
    "gttgtkno",
    "tgynttkn",
    "tgnttkdn",
    ".tgttkdn",
    "..ttkddn",
    "...kdddn",
    "...kddnn",
    "....kdnn",
    "....kddn",
    ".....kdd",
    "......o.",
    ".....oo.",
  ],
};

// Palm squirrel holding a gold coin: the CFO, who looks after the money.
const SQUIRREL: Drawing = {
  animal: "squirrel",
  palette: {
    e: LINE, s: "#9a7b5a", d: "#5b4430", l: "#eedcbf", p: "#e87d8c",
    y: "#f5c400", c: "#b98900",
  },
  rows: [
    "..........ssss..",
    ".........sdssss.",
    "...ss....sdsssss",
    "..sssss...sdssss",
    ".sseslss...sdsss",
    "pssslllss...sdss",
    ".sslllsds...sdss",
    "..sslldsss..sdss",
    ".cyyclldssssdss.",
    "cyyyyclldssssds.",
    "cyyyycllldsssss.",
    ".cyyc.llldsssss.",
    "......lllddsss..",
    ".....sllllsss...",
    ".....ss..ss.....",
    "....sss..sss....",
  ],
};

// Fox, sharp-eared and alert: the Funding Finder, who sniffs out schemes and investors.
const FOX: Drawing = {
  animal: "fox",
  palette: { k: LINE, e: LINE, n: LINE, f: "#e8731a", w: "#ffffff", d: "#6b3410" },
  rows: [
    ".kk..........kk.",
    ".kfk........kfk.",
    ".kdfk......kfdk.",
    ".kddfkkkkkkfddk.",
    ".kffffffffffffk.",
    "kffffffffffffffk",
    "kffeffffffffeffk",
    "kwwwffffffffwwwk",
    ".kwwwwwnnwwwwwk.",
    "..kwwwwwwwwwwk..",
    "...kfwwwwwwfk...",
    "..kffwwwwwwffkf.",
    "..kffwwwwwwffkff",
    "..kfffwwwwfffkfw",
    "..kddffffffddkww",
    "...kk......kk...",
  ],
};

// Tiger wearing a crown: the CEO.
const TIGER: Drawing = {
  animal: "tiger",
  palette: {
    k: LINE, e: LINE, o: "#f08c1a", w: "#ffffff", y: "#f5c400",
    r: "#d52b1e", p: "#e86a7a",
  },
  mirrored: true,
  rows: [
    "....y..y",
    "....yyyy",
    "....yryy",
    ".kk.kkkk",
    "kokkoook",
    "kokookok",
    "koweoooo",
    "kkookwww",
    "kkoowwwp",
    ".kowwwkw",
    ".kkowwww",
    "..koooko",
    "..kkowww",
    "..koowww",
    "..kokooo",
    "..kwwk..",
  ],
};

// Elephant in a hard hat: the COO, who runs operations.
const ELEPHANT: Drawing = {
  animal: "elephant",
  palette: {
    k: LINE, e: LINE, g: "#9aa5b1", d: "#66727e", p: "#eaa8b8",
    y: "#f5c400", w: "#ffffff",
  },
  mirrored: true,
  rows: [
    ".....kkk",
    "....kyyy",
    "...kyyyy",
    "..kkkkkk",
    "kddkgggg",
    "kdpdgggg",
    "kdppgegg",
    "kdppgggg",
    "kdpdgggg",
    ".kddkgwg",
    "..kkdgwg",
    "...kggkg",
    "...kggkg",
    "...kggkg",
    "...kggkk",
    "...kddk.",
  ],
};

// Otter holding a shell: the CCO, who builds sales and partnerships.
const OTTER: Drawing = {
  animal: "otter",
  palette: { k: LINE, e: LINE, n: LINE, b: "#7a4b2a", l: "#dcb88f", c: "#3fb8c4" },
  mirrored: true,
  rows: [
    "........",
    ".kk.kkkk",
    ".kbkbbbb",
    ".kbbbbbb",
    ".kbbebbb",
    "kkblllll",
    ".kblllln",
    "k.kbllll",
    "..kbbbbb",
    ".kbbblll",
    ".kbbbkcc",
    ".kbbbkcc",
    "..kbbbkk",
    "..kbbbbb",
    "...kkbbb",
    "..kllk..",
  ],
};

function toPixels(drawing: Drawing): SpritePixel[] {
  const pixels: SpritePixel[] = [];
  drawing.rows.forEach((half, y) => {
    const row = drawing.mirrored ? half + [...half].reverse().join("") : half;
    // One rectangle per run of the same colour keeps the SVG small.
    let x = 0;
    while (x < row.length) {
      const letter = row[x];
      let end = x + 1;
      while (end < row.length && row[end] === letter) end += 1;
      const fill = drawing.palette[letter];
      if (letter !== "." && fill) pixels.push({ x, y, w: end - x, fill });
      x = end;
    }
  });
  return pixels;
}

const DRAWINGS: Record<string, Drawing> = {
  strategist: OWL,
  cmo: PEACOCK,
  cfo: SQUIRREL,
  funding_finder: FOX,
  ceo: TIGER,
  coo: ELEPHANT,
  cco: OTTER,
};

// Built once at import time and looked up by role.
const SPRITES: Record<string, Sprite> = Object.fromEntries(
  Object.entries(DRAWINGS).map(([role, d]) => [role, { animal: d.animal, pixels: toPixels(d) }]),
);

export function spriteOf(role: string): Sprite | null {
  return SPRITES[role] ?? null;
}
