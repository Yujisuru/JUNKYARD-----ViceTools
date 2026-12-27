// What the game's files call a garment, in words: shoessneakers_mr1_003 -> Sneakers, in the slot Shoes.
const SORTS = {
  shoes: ['Shoes', 'shoes'], boots: ['Shoes', 'boots'], socks: ['Socks', 'socks'], pants: ['Trousers, shorts or skirt', 'trousers'], shorts: ['Trousers, shorts or skirt', 'shorts'], skirt: ['Trousers, shorts or skirt', 'skirt'],
  tshirt: ['Top', 'T-shirt'], tanktop: ['Top', 'tank top'], bodice: ['Top', 'top'], basetops: ['Top', 'base layer'], basebottoms: ['Leggings', 'base layer'], shirt: ['Shirt', 'shirt'], jacket: ['Jacket', 'jacket'], coat: ['Jacket', 'coat'],
  hoodie: ['Sweater or hoodie', 'hoodie'], sweatshirt: ['Sweater or hoodie', 'sweatshirt'], gilet: ['Gilet', 'gilet'], vest: ['Gilet', 'vest'], dress: ['Full body', 'dress'], fullbody: ['Full body', 'suit'], swimsuit: ['Swimsuit', 'swimsuit'],
  bra: ['Bra or bikini top', 'bra'], lingerie: ['Underwear', 'lingerie'], undies: ['Underwear', 'underwear'], tape: ['Bra or bikini top', ''], hat: ['Hat', 'hat'], fitted: ['Hat', ''], bandana: ['Hat', 'bandana'], helmet: ['Helmet', 'helmet'],
  masks: ['Mask', 'mask'], wrap: ['Mask', 'face wrap'], goggles: ['Glasses', 'goggles'], shades: ['Glasses', 'shades'], specs: ['Glasses', 'glasses'], watch: ['Watch', 'watch'], bracelet: ['Bracelet', 'bracelet'], anklets: ['Bracelet', 'anklet'],
  rings: ['Rings', 'rings'], necklace: ['Necklace', 'necklace'], neckwear: ['Neckwear', ''], piercings: ['Earrings', 'piercings'], piercing: ['Earrings', 'piercing'], earrings: ['Earrings', 'earrings'], gloves: ['Gloves', 'gloves'],
  backpack: ['Bag', 'backpack'], armor: ['Body armour', 'armour'], beltattachment: ['Belts and straps', 'belt kit'], beltbuckle: ['Belts and straps', 'buckle'], holsters: ['Belts and straps', 'holster'], suspenders: ['Belts and straps', 'braces'],
  badge: ['Costume pieces', 'badge'], patch: ['Costume pieces', 'patch'], pins: ['Costume pieces', 'pins'], tag: ['Costume pieces', 'tag'], apron: ['Costume pieces', 'apron'], costume: ['Costume pieces', 'costume'], lights: ['Costume pieces', 'light']};
const WORDS = {flipflops: 'flip-flops', capcasual: 'cap', caparmy: 'army cap', flatcap: 'flat cap', gstring: 'G-string', lifevest: 'life vest', hivis: 'high-vis', assort: 'assorted', ice: 'diamond', kneehigh: 'knee-high', cateye: 'cat-eye', showercap: 'shower cap',
  headlamp: 'head lamp', bowtie: 'bow tie', pussybow: 'pussy-bow tie', neckgaiter: 'neck gaiter', policegeneric: 'police', policeofficer: 'police', highwaypatrolsheriff: 'sheriff', swatgeneric: 'SWAT', legtactical: 'leg', shoulderpolice: 'shoulder',
  offshoulder: 'off-shoulder', fannypack: 'bum bag', hotpants: 'hot pants', splate: 'plate', aviators: 'aviator', courts: 'high heels', covers: 'shoe covers', brogues: 'brogue', vneck: 'V-neck', sailortie: 'sailor tie', nolapel: 'plain', heatresistant: 'heat-resistant',
  fullcup: 'full-cup', legutility: 'leg', climbers: 'climber', invearlobeshoop: 'ear', invearlobesstud: 'ear', invliphoop: 'lip', weights: 'weighted', medicaldressing: 'bandage', towelneck: 'towel', scrubs: 'scrub'};
const ALONE = new Set(['sneakers', 'jeans', 'flip-flops', 'loafers', 'sandals', 'slippers', 'clogs', 'flippers', 'leggings', 'chinos', 'hot pants', 'blazer', 'cardigan', 'robe', 'shacket', 'cap', 'army cap', 'flat cap', 'beanie', 'fedora', 'visor', 'boater',
  'balaclava', 'bandana', 'hood', 'neck gaiter', 'G-string', 'thong', 'briefs', 'boxers', 'overalls', 'romper', 'jumpsuit', 'bodysuit', 'boilersuit', 'life vest', 'blouse', 'corset', 'bustier', 'tie', 'sailor tie', 'nightgown', 'playsuit', 'flightsuit', 'high heels', 'shoe covers', 'bandage', 'towel', 'stethoscope', 'necklace', 'teddy', 'bum bag']);

export function pieceName(model) {                                             // {n: name, s: slot} or null
  const t = /([a-z]+)_[a-z]{1,2}\d_\d+/.exec(model || '')?.[1];
  if (!t) return null;
  const head = Object.keys(SORTS).filter(k => t.startsWith(k)).sort((a, b) => b.length - a.length)[0], [s, noun] = SORTS[head] || ['Costume pieces', ''];
  const rest = head === 'armor' ? 'body' : head === 'shorts' ? {jeans: 'denim', chinos: 'chino'}[t.slice(6)] || t.slice(6) : !head ? /^sc[a-z]*demon$/.test(t) ? 'demon part' : t : t.slice(head.length), w = WORDS[rest] ?? rest, n = (ALONE.has(w) ? w : `${w} ${noun}`).trim();
  return {n: n[0].toUpperCase() + n.slice(1), s};
}

// Everyone that a batch made and the app's list doesn't have, put into the list, those with a name first. And for each what they wear, in words.
export function together(own, more, known) {                                   // known: code -> a garment's name in the wardrobe
  for (const p of [...own, ...more]) {
    const m = (p.models || '').split(' '), on = [...new Set(p.c.split(' ').map((c, i) => known(c.slice(0, 8)) || pieceName(m[i])?.n).filter(Boolean))];
    if (p.models !== undefined) p.b = on.slice(0, 3).join(', ');
    p.on = on.join(', ').toLowerCase();
  }
  return more.length ? [...own, ...more].sort((a, b) => (a.u || 0) - (b.u || 0) || a.n.localeCompare(b.n)) : own;
}

// The people that a search means: by name, model or number first, then by what they wear. "high heels" stays together there.
export function people(list, q) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean), said = words.join(' ');
  const named = list.filter(p => words.every(x => p.t.includes(x))), have = new Set(named);
  return [...named, ...(said.length > 2 ? list.filter(p => !have.has(p) && p.on && (p.on.includes(said) || words.length > 1 && words.every(x => p.on.includes(x)))) : [])];
}
