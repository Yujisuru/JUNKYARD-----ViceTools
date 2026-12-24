"""Which GTA VI outfit slot each piece of a VRChat outfit goes into.

The slots are Save Garage's (its Custom hash section's list, engine/charlookshash.py SLOTS: the outfit slots of
Lucia's and Jason's wardrobe items). A piece is placed by its name first (English, Japanese, the words Booth
creators use), then by where it sits on the avatar's body. With a Save Garage folder, the garments Lucia owns in
that slot are offered as the ones to reshape (`suggest`).
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field

import numpy as np

# Save Garage's slots: item-catalogue slot hash -> the page's name, in the page's order
SLOTS = {
    "025dd593": "Top", "f3c4b861": "Shirt", "022bd537": "Jacket", "106d71ba": "Sweater or hoodie",
    "7b3af719": "Trousers, shorts or skirt", "85fc2386": "Shoes", "74b680fb": "Socks", "a037e99f": "Hat",
    "31ef8d0c": "Mask", "671df70d": "Glasses", "01add2ee": "Watch", "0c065c44": "Bracelet", "a94cdcc3": "Necklace",
    "5f8d7725": "Earrings", "3edc3c10": "Bra or bikini top", "75eb6957": "Underwear", "2d09b655": "Swimsuit",
    "f5da1b9e": "Bag",
}
SLOT_HASH = {v: k for k, v in SLOTS.items()}

# every slot of the wardrobe in the app's window
ALL = ("Top", "Shirt", "Jacket", "Gilet", "Sweater or hoodie", "Trousers, shorts or skirt", "Leggings", "Full body", "Shoes", "Socks", "Hat", "Helmet", "Headphones", "Mask", "Glasses",
       "Watch", "Bracelet", "Rings", "Necklace", "Earrings", "Bra or bikini top", "Underwear", "Swimsuit", "Body armour", "Bag", "Gloves", "Neckwear", "Belts and straps", "Costume pieces", "Hair")

# GTA VI garment types (the <type> of garment_s01_<type>_fr1_...) that Lucia's wardrobe holds in each slot, most
# common first (from the game's item catalogue as Save Garage has it)
SLOT_TYPES = {
    "Top": ["tshirtcrewneck", "tshirtcrop", "tanktopcasual", "tanktopcropped", "tanktopsports", "bodicebustier",
            "bodicecorset", "tshirtsports", "tshirtraglan", "basetopssports"],
    "Shirt": ["shirtcasual", "shirtcrop", "tshirtsports", "shirttactical", "shirtdress"],
    "Jacket": ["jacketdenim", "jackettrack", "jacketblazer", "jacketcardigan", "jacketbomber", "jacketbiker",
               "jacketracer", "jacketfur", "jacketbaseball"],
    "Sweater or hoodie": ["sweatshirtcrewneck", "hoodiezip", "hoodiepullover"],
    "Trousers, shorts or skirt": ["pantsjeans", "pantscargo", "dressmini", "shortsjeans", "skirtpencil", "pantstrack",
                                  "skirttube", "pantsleggings", "shortscasual", "shortssports", "basebottomssports"],
    "Shoes": ["shoessneakers", "shoesflipflops", "shoescourts", "shoessandals", "shoescanvas", "shoesclogs",
              "bootskneehigh", "bootslogger", "bootscasual", "shoesslippers", "bootstactical"],
    "Socks": ["sockssports"],
    "Hat": ["hatcapcasual", "hatbucket", "hatvisor", "bandanapirate", "hatfedora", "hatcaparmy", "hatbeanie", "hatsun",
            "hatcowboy", "bandanaheadband"],
    "Mask": ["wrapbandana", "wrapbalaclava", "wrapneckgaiter", "maskstactical", "masksnovelty", "maskssurgical"],
    "Glasses": ["shadessquare", "shadeswrap", "shadesrectangle", "shadesround", "shadescateye", "specsrectangle",
                "shadesaviators", "specssafety", "shadesnovelty", "shadessports", "shadesbutterfly"],
    "Watch": ["watchcasual", "watchcrowex", "watchblancgiroux", "watchnovak", "watchdress"],
    "Bracelet": ["braceletchain", "braceletbangle", "braceletdisposable", "braceletbeaded", "braceletwoven"],
    "Necklace": ["necklacechain", "necklacebead", "necklacependant"],
    "Earrings": ["piercinginvearlobesmulti", "piercingshoop", "piercingsdrop", "piercingsdangle"],
    "Bra or bikini top": ["brabikini", "brasports", "brastrapless", "basetopssports", "brabalcony"],
    "Underwear": ["undiesswimming", "undiesthong", "basebottomssports", "undiesgstring", "basebottomstights"],
    "Swimsuit": ["swimsuitsport", "swimsuitplunge", "swimsuithalter"],
    "Bag": [],
    # in the app's wardrobe besides
    "Full body": ["shirtdress", "dress", "fullbodybodysuit", "fullbodyromper", "fullbodysport", "fullbodyboilersuit"],
    "Leggings": ["pantsleggings", "basebottoms"],
    # the game's own hair is strands that it grows and moves itself, with no mesh to replace. A full-head mask makes it hide the wearer's
    # hair, so hair from an avatar takes such a mask's place (kits.Kits.hide_hair)
    "Hair": ["masksnovelty"],
    "Rings": ["ringsassort", "ringssignet"],
}

# words in a piece's name -> slot; checked in this order, so the more specific phrases come first
NAME_RULES: list[tuple[str, str]] = [
    (r"\bhair(s|style|base|front|back|side|long|short)?\b(?!.?(pins?|clips?|bands?|ties?|ribbons?|acc|orn|bows?|deco))|\bwig\b|twin.?tails?|pony.?tails?|\bbangs\b|\bahoge\b|"
     r"髪(?!飾|留|型)|ヘア(?!ピン|バンド|ゴム|アクセ|クリップ|リボン)|ツインテ|ポニテ|アホ毛|헤어(?!핀|밴드)|머리카락", "Hair"),
    (r"beanie|knit.?(hat|cap)|ニット帽", "Hat"),
    (r"bikini.?(top|tops|bra)|\bbra\b|brassiere|ブラ|ビキニ.?トップ|bandeau", "Bra or bikini top"),
    (r"bikini.?(bottom|bottoms|pants|shorts)|panties|panty|shorts?.?swim|swim.?(pants|briefs|bottom)|ショーツ|"
     r"パンティ|ビキニ.?(ボトム|パンツ)|underwear|lingerie.?(bottom|pants)|thong|g.?string", "Underwear"),
    (r"swim.?suit|one.?piece.?swim|monokini|leotard|水着|スク水|ワンピース水着", "Swimsuit"),
    (r"\bjump.?suit|\bplay.?suit|\bromper|\bbody.?suit|\bcat.?suit|\boveralls?\b|\b(sun|mini|maxi|midi|night|shift|slip)?.?dress(es)?\b(?!.?(shirt|pants|shoe|trouser|watch))|\bgown\b|ワンピース|ドレス|"
     r"オールインワン|つなぎ", "Full body"),
    (r"hood(ie|y)?|parka|parker|sweat.?shirt|sweater|jumper|pullover|knit|パーカー|セーター|ニット|トレーナー",
     "Sweater or hoodie"),
    (r"jacket|coat|blazer|cardigan|outer|bomber|windbreaker|ジャケット|コート|カーディガン|ブルゾン|アウター", "Jacket"),
    (r"\bt.?shirt|\btee\b|\btank|camisole|\bcami\b|crop.?top|tube.?top|bustier|corset|halter.?top|\btops?\b|キャミ|"
     r"タンクトップ|トップス|チューブトップ", "Top"),
    (r"shirt|blouse|ブラウス|シャツ", "Shirt"),
    (r"ショートパンツ|ロングパンツ|ホットパンツ|short.?pants|long.?pants|hot.?pants", "Trousers, shorts or skirt"),
    (r"^pants$|^パンツ$|\bpanties\b", "Underwear?"),  # VRChat creators' "pants" is often underwear: by body
    (r"skirt|shorts|trousers|jeans|denim|slacks|leggings|pants|hakama|スカート|ショートパンツ|ズボン|ジーンズ|"
     r"レギンス|パンツ", "Trousers, shorts or skirt"),
    (r"sock|stocking|tights|pantyhose|kneehigh|over.?knee|ソックス|靴下|タイツ|ストッキング|ニーハイ", "Socks"),
    (r"shoe|sandal|boot|sneaker|heel|loafer|pump|slipper|flip.?flop|geta|靴|シューズ|サンダル|ブーツ|スニーカー|"
     r"ヒール|ローファー", "Shoes"),
    (r"glass|goggle|megane|eyewear|spectacle|shades|眼鏡|メガネ|サングラス|ゴーグル", "Glasses"),
    (r"\bhat\b|\bhats\b|\bcap\b|beret|helmet|visor|bonnet|帽子|キャップ|ハット|ベレー", "Hat"),
    (r"mask|balaclava|bandana|マスク", "Mask"),
    (r"watch|wristwatch|時計", "Watch"),
    (r"bracelet|bangle|wristband|armlet|ブレスレット|バングル", "Bracelet"),
    (r"necklace|choker|pendant|collar|ネックレス|チョーカー|ペンダント", "Necklace"),
    (r"earring|ear.?ring|pierce|piercing|イヤリング|ピアス", "Earrings"),
    (r"\bbag\b|backpack|purse|pouch|rucksack|バッグ|リュック|ポーチ", "Bag"),
]
# names that are no outfit slot: body, hair and accessories the wardrobe has no place for
NO_SLOT = re.compile(r"\bbody\b|^body|hair|\btail|\bears?\b|kemomimi|\bwings?\b|ribbon|garter|\bbow\b|glove|"
                     r"tattoo|\bnails?\b|armature|\beyes?\b|\bface\b|\bhead\b|リボン|しっぽ|尻尾|耳|羽|髪|手袋|"
                     r"ガーター|素体", re.I)

# Garments with a hood, or loose cloth that the game moves by itself. It looks that up by the garment's name, so it goes on when another
# model has the name: the lead's hair then rests on, and is pushed about by, a hood that isn't drawn any more. They come last.
MOVES_ITSELF = re.compile(r"hood|poncho|cape|robe|gown|coatturnout|scarf")

# words in a piece's name -> preferred garment types within its slot
TYPE_WORDS: list[tuple[str, list[str]]] = [
    (r"zip|parka|parker|パーカー|hood|sweat|knit|sweater|crew", ["sweatshirtcrewneck"]),
    (r"denim|jean", ["jacketdenim", "pantsjeans", "shortsjeans"]),
    (r"track|jersey|windbreaker", ["jackettrack", "pantstrack"]),
    (r"blazer|suit", ["jacketblazer"]),
    (r"cardigan", ["jacketcardigan"]),
    (r"bomber|flight|ma.?1", ["jacketbomber"]),
    (r"biker|rider|leather", ["jacketbiker"]),
    (r"crop", ["tshirtcrop", "tanktopcropped", "shirtcrop"]),
    (r"tank|camisole|cami\b|キャミ", ["tanktopcasual", "tanktopcropped"]),
    (r"corset", ["bodicecorset"]),
    (r"bustier|tube", ["bodicebustier", "brastrapless"]),
    (r"bikini|ビキニ", ["brabikini", "undiesswimming"]),
    (r"sport", ["brasports", "tanktopsports", "shortssports", "swimsuitsport"]),
    (r"thong|g.?string", ["undiesthong", "undiesgstring"]),
    (r"halter", ["swimsuithalter", "brabikini"]),
    (r"plunge", ["swimsuitplunge"]),
    (r"mini.?skirt|mini\b", ["dressmini", "skirtpencil"]),
    (r"skirt|スカート", ["skirtpencil", "skirttube", "dressmini"]),
    (r"short", ["shortscasual", "shortsjeans", "shortssports"]),
    (r"hot.?pants|booty|daisy", ["shortsjeans", "shortscasual"]),
    (r"legging|tights", ["pantsleggings"]),
    (r"cargo", ["pantscargo"]),
    (r"sandal|サンダル", ["shoessandals", "shoesflipflops"]),
    (r"flip|slide|beach", ["shoesflipflops"]),
    (r"heel|pump|court|ヒール", ["shoescourts"]),
    (r"knee.?high|long.?boot", ["bootskneehigh"]),
    (r"boot|ブーツ", ["bootscasual", "bootskneehigh", "bootslogger"]),
    (r"sneaker|スニーカー", ["shoessneakers", "shoescanvas"]),
    (r"loafer|slipper|clog", ["shoesslippers", "shoesclogs"]),
    (r"aviator|teardrop", ["shadesaviators"]),
    (r"round", ["shadesround"]),
    (r"cat.?eye", ["shadescateye"]),
    (r"spec|megane|メガネ|眼鏡", ["specsrectangle"]),
    (r"sun.?hat|wide|brim|straw|麦わら", ["hatsun", "hatfedora"]),
    (r"bucket", ["hatbucket"]),
    (r"cap\b|キャップ", ["hatcapcasual"]),
    (r"beanie|knit.?hat|ニット帽", ["hatbeanie"]),
    (r"fedora|panama", ["hatfedora"]),
    (r"cowboy", ["hatcowboy"]),
    (r"visor", ["hatvisor"]),
    (r"choker|chain|チョーカー", ["necklacechain"]),
    (r"pendant", ["necklacependant"]),
    (r"bead", ["necklacebead", "braceletbeaded"]),
    (r"hoop", ["piercingshoop"]),
    (r"bangle", ["braceletbangle"]),
]


def _words(name: str) -> str:
    """A piece's name as words: 'Bikini.Tops' -> 'bikini tops', '1-a.' prefixes and numbers dropped."""
    n = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    n = re.sub(r"^\d[\d\-a-z]{0,3}\.(?=\D)", "", n.strip(), flags=re.I)  # "1-a.Bikini" -> "Bikini"
    n = n.replace("_", " ").replace(".", " ").replace("-", " ")
    return re.sub(r"\s+", " ", n).strip().lower()


@dataclass
class Placement:
    piece: str
    slot: str | None  # None: no outfit slot fits
    how: str  # "name" (and the words that decided), "body position", or why none fits
    types: list[str] = field(default_factory=list)  # garment types to reshape, best first


def by_name(name: str) -> tuple[str | None, str]:
    w = _words(name)
    for pat, slot in NAME_RULES:
        m = re.search(pat, w, re.I)
        if m:
            return slot, f"name: '{m.group(0)}'"
    if NO_SLOT.search(w):
        return None, f"'{name}' has no outfit slot in GTA VI (body, hair, ribbons, tails and such)"
    return None, ""


def by_body(positions: np.ndarray, lm) -> tuple[str | None, str]:
    """Where a piece sits on the avatar (its landmarks): feet, legs, hips, torso, neck or head."""
    if lm is None or len(positions) == 0:
        return None, "no name match and no skeleton to place it by"
    h = lm.heights
    y = positions[:, 1]
    lo, hi, mid = float(np.percentile(y, 2)), float(np.percentile(y, 98)), float(np.median(y))
    feet, knee, hips = h.get("feet"), h.get("knee"), h.get("hips")
    sh, neck, head = h.get("shoulders"), h.get("neck"), h.get("head")
    if feet is not None and knee is not None and hi < knee and mid < (feet + knee) / 2:
        return "Shoes", "body position: at the feet"
    if head is not None and lo > (neck if neck is not None else head) - 0.01:
        width = float(np.ptp(positions[:, 0]))
        if hi - lo < 0.08 and width < 0.2:
            return "Glasses", "body position: small, at the face"
        return "Hat", "body position: on the head"
    if neck is not None and sh is not None and lo > sh - 0.05 and hi < (head if head is not None else neck + 0.15):
        return "Necklace", "body position: around the neck"
    if hips is not None and hi < (hips + (sh - hips) * 0.25 if sh is not None else hips + 0.1) and lo > (
            knee if knee is not None else hips - 0.4) - 0.02 and hi - lo < 0.25:
        return "Underwear", "body position: at the hips only"
    if hips is not None and mid < hips:
        return "Trousers, shorts or skirt", "body position: hips and legs"
    if sh is not None and lo > (hips if hips is not None else sh - 0.4):
        return "Top", "body position: torso"
    return "Top", "body position: torso (best guess)"


def place(name: str, positions: np.ndarray, lm, extra_names: list[str] | None = None) -> Placement:
    slot, how = by_name(name)
    if slot is None and not how:
        for alt in extra_names or []:  # the piece's material names
            slot, how = by_name(alt)
            if slot is not None:
                how = how.replace("name:", "material name:")
                break
            how = ""
    if slot is None and not how:
        slot, how = by_body(positions, lm)
    if slot == "Underwear?":  # "pants": underwear unless it reaches down the legs
        body, _ = by_body(positions, lm)
        slot = "Trousers, shorts or skirt" if body == "Trousers, shorts or skirt" else "Underwear"
        how += f", and by body position {slot.lower()}"
    p = Placement(name, slot, how)
    if slot:
        p.types = rank_types(name + " " + " ".join(extra_names or []), slot)
        if slot == "Hat" and len(positions):
            ext = np.ptp(np.asarray(positions), axis=0)
            if max(ext[0], ext[2]) > 1.8 * ext[1] and max(ext[0], ext[2]) > 0.35:  # a wide brim
                p.types = ["hatsun", "hatfedora"] + [t for t in p.types if t not in ("hatsun", "hatfedora")]
    return p


SIMS = {  # a Sims 4 body type -> its usual slot, and the others its name may call for
    1: ("Hat", {"Mask", "Glasses"}), 5: ("Full body", {"Swimsuit"}), 6: ("Top", {"Shirt", "Jacket", "Sweater or hoodie", "Bra or bikini top"}),
    7: ("Trousers, shorts or skirt", {"Underwear"}), 8: ("Shoes", set()), 0x0A: ("Earrings", set()), 0x0B: ("Glasses", {"Mask"}), 0x0C: ("Necklace", set()),
    0x0E: ("Bracelet", {"Watch"}), 0x0F: ("Bracelet", {"Watch"}), 0x24: ("Socks", set()), 0x2A: ("Leggings", {"Socks"}),
    **{t: ("Rings", set()) for t in range(0x16, 0x1C)},
}


def place_sims(name: str, body_type: int | None, kind: str, positions: np.ndarray, lm) -> Placement:
    """The Sims 4 says where a piece is worn; its name says more (a top can be a jacket, a whole outfit a swimsuit)."""
    if body_type not in SIMS:
        if body_type is None or body_type == 9:
            return place(name, positions, lm, [])
        return Placement(name, None, f"The Sims 4 calls it \"{kind.lower()}\", which has no outfit slot in GTA VI")
    slot, may = SIMS[body_type]
    said, _ = by_name(name)
    if said in may:
        slot = said
    elif body_type == 7 and re.search(r"legging|tights", _words(name)):
        slot = "Leggings"
    p = Placement(name, slot, f"The Sims 4's own category: {kind.lower()}")
    p.types = rank_types(name, slot)
    return p


def rank_types(text: str, slot: str) -> list[str]:
    w = _words(text)
    pool = SLOT_TYPES.get(slot, [])
    first: list[str] = []
    for pat, types in TYPE_WORDS:
        if re.search(pat, w, re.I):
            first += [t for t in types if t in pool and t not in first]
    return sorted(first + [t for t in pool if t not in first], key=lambda t: bool(MOVES_ITSELF.search(t)))


# --- Lucia's garments from a Save Garage folder ------------------------------------------------------------------

@dataclass
class Candidate:
    model: str  # garment model, e.g. hoodiezip_fr1_008
    type: str
    names: list[str]  # the game's names of its styles (one model is sold as several), where it has them
    colours: list[tuple[str, str | None, str | None]]  # (item hash, colour name, catalogue tag)
    pattern: str  # the vicerpf entry pattern of its model: <model>_*+hi.zdd

    @property
    def tested(self) -> bool:
        return any(tag == "game" for _i, _c, tag in self.colours)


def _load_save_garage(folder: str):
    eng = os.path.join(folder, "engine")
    if not os.path.isfile(os.path.join(eng, "itemcatalog.py")):
        raise FileNotFoundError(f"no Save Garage engine folder in {folder} (looked for engine/itemcatalog.py)")
    sys.path.insert(0, eng)
    try:
        import garmentfamilies  # type: ignore
        import itemcatalog  # type: ignore
    finally:
        sys.path.remove(eng)
    return itemcatalog, garmentfamilies


def suggest(folder: str, slot: str, types: list[str], who: str = "lucia", limit: int = 6) -> list[Candidate]:
    """Lucia's garments in this slot whose type is one of `types` (best first), from Save Garage's own data."""
    ic, gf = _load_save_garage(folder)
    tag = {}
    sh = SLOT_HASH.get(slot)
    code = "L" if who == "lucia" else "J"
    for d in ic.ITEMS:
        if d.get("l") == 4 and code in d.get("c", "") and d.get("s") == sh:
            tags = d.get("tg") or []
            tag[d["id"]] = tags[0] if tags else None
    by_model: dict[str, Candidate] = {}
    for key, fam in gf.FAMILIES.items():
        f_who, model, ftype, _style, name = fam[0], fam[1], fam[2], fam[3], fam[4]
        if f_who != who or ftype not in types:
            continue
        cols = []
        for item in fam[6]:
            if item not in tag:
                continue
            v = gf.VARIANTS.get(item)
            cols.append((item, v[1] if v else None, tag[item]))
        if not cols:
            continue
        c = by_model.get(model)
        if c is None:
            c = by_model[model] = Candidate(model, ftype, [], [], f"{model}_*+hi.zdd")
        if name and name not in c.names:
            c.names.append(name)
        c.colours += cols
    order = {t: i for i, t in enumerate(types)}
    out = sorted(by_model.values(), key=lambda c: (order.get(c.type, 99), not c.tested, -len(c.colours), c.model))
    return out[:limit]
