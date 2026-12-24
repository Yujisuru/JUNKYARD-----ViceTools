"""Kit records in the form vicerpf writes the game's kit file as XML (made up; no game data)."""
from junkyard import kits
from junkyard.vicemod import name64


def nm(name):
    return f"{name64(name):016x}"


def variant(name, piece, colour="1111111111111111", cloth=True, hides=((("0xB4D9D470"), "f" * 64), ("0xE0622B84", "0" * 63 + "8")), first="model", asks=None):
    sx = kits.swap_hex
    pics = [f'                  <_0x41ACF8EB hex="1">{sx(piece)}</_0x41ACF8EB>',
            f'                  <_0xEAD733FC hex="1">{sx(colour)}</_0xEAD733FC>',
            '                  <_0xD689B17F hex="1">2222222222222222</_0xD689B17F>',
            '                  <_0x9D1000D8 hex="1">3333333333333333</_0x9D1000D8>']
    out = ['              <Item>', f'                <_0x3EADDCD7>{name}</_0x3EADDCD7>']
    hide = [f'                <_0x35FF19D7 n="{len(hides)}">']
    for layer, bits in hides:
        hide += ['                  <Item>', f'                    <_0x6098A50E>{layer}</_0x6098A50E>',
                 f'                    <_0x063FA3F2 hex="1">{bits}</_0x063FA3F2>', '                  </Item>']
    hide += ['                </_0x35FF19D7>'] if hides else []
    if not hides:
        hide = ['                <_0x35FF19D7 n="0" />']
    block = ['                <_0xE7CB9E1B>'] + pics + ['                  <_0xB70A22C1 n="1">', '                    <Item>',
             f'                      <_0x6098A50E>{"0x1A271DE4" if cloth else "0x1D543995"}</_0x6098A50E>',
             '                      <_0x7DEBA6F8 hex="1">4444444444444444</_0x7DEBA6F8>', '                    </Item>',
             '                  </_0xB70A22C1>', '                </_0xE7CB9E1B>']
    out += (hide + block) if first == "hides" else (block + hide)
    if asks is not None:
        out += [f'                <_0x83698D93 n="{len(asks)}">'] + [f"                  <Item>{x}</Item>" for x in asks] + ["                </_0x83698D93>"] if asks else ['                <_0x83698D93 n="0" />']
    return out + ['              </Item>']


def record(kid, parent="00000000", look="00000000", variants=()):
    out = ['        <Item type="_0xF795E8BA">', f'          <_0x65121749>0x{kid.upper()}</_0x65121749>',
           f'          <_0x080EEC39>0x{parent.upper()}</_0x080EEC39>', f'          <_0xE13EBAF8>0x{look.upper()}</_0xE13EBAF8>']
    if variants:
        out += [f'            <_0x9BC5F0AA n="{len(variants)}">'] + [x for v in variants for x in v] + ['            </_0x9BC5F0AA>']
    return out + ['        </Item>']


def xml(records):
    return "\n".join(['<?xml version="1.0" encoding="UTF-8"?>', '<_0x11111111>', '    <_0x22222222>', '      <_0x33333333 n="1">']
                     + [x for r in records for x in r] + ['      </_0x33333333>', '    </_0x22222222>', '</_0x11111111>'])


def outfit(oid, kind, pieces):
    """One list of a character's file: a whole person (kind "character") or a part of one (a head)."""
    rows = [x for p, shape in pieces for x in ('          <Item type="_0x67E54CB2">', f"            <_0x65121749>0x{p.upper()}</_0x65121749>", f"            <_0x3EADDCD7>{shape}</_0x3EADDCD7>", "          </Item>")]
    return ["        <Item>", f"          <_0x65121749>0x{oid.upper()}</_0x65121749>", '          <_0x12F85293 n="1">', "            <Item>", "              <_0x6098A50E>0x2D497CDB</_0x6098A50E>",
            '              <_0x063FA3F2 n="1">', f"                <Item>{kind}</Item>", "              </_0x063FA3F2>", "            </Item>", "          </_0x12F85293>",
            f'          <_0xFB5BB20D n="{len(pieces)}">'] + rows + ["          </_0xFB5BB20D>", "        </Item>"]


def person(records, outfits):
    """A character's own file: copies of the kits they use, and what they wear."""
    return xml(records).replace("</_0x11111111>", "\n".join([f'    <_0x9BCF5F90 n="{len(outfits)}">'] + [x for o in outfits for x in o] + ["    </_0x9BCF5F90>", "</_0x11111111>"]))


HOODIE, HOODIE_ALT = "hoodiezip_fr1_008_regular_c_long_full", "hoodiezip_fr1_008_regular_c_long_alt_01"
TANK, SHORTS = "tanktopcropped_fr1_004_slim_cc_full", "shortsjeans_fr1_018_slim_lw_short_full"
TANK_ALT = "tanktopcropped_fr1_004_slim_cc_alt_01"
HEAD, HAIR = "head_fr1_cau_004_m", "hairlong_fr1_003_loose"
SHIRT = "tshirtcrewneck_fr1_001_slim_cc_un_short_full"
NONE = "f1f972a2338a2a96"
MASK = "masksnovelty_fr1_046_regular_ws00_full"  # a full-head one: it hides the face and the hair


def vicki():
    """Vicki's own file: her clothes as the wardrobe has them, her head and hair, and two more outfits (one of them twice)."""
    base = ("d7ecebfc", "Base")
    return person([record("ee000001", variants=[variant("Base", nm(SHORTS))]), record("c679fde8", "ee000001", "c0c0c0c0"),
                   record("ee000002", variants=[variant("Base", nm(TANK)), variant("0x0CA9532A", nm(TANK_ALT))]), record("0505c0fb", "ee000002", "c1c1c1c1"),
                   record("aa000001", variants=[variant("Base", nm(HOODIE))]), record("98a3197b", "aa000001", "c0c0c0c0"),
                   record("ce4dee0e", variants=[variant("Base", nm(HEAD))]), record("49ac91c5", variants=[variant("Base", nm(HAIR))]),
                   record("d7ecebfc", variants=[variant("Base", nm("hand_fr1_000_nude_cull"))])],
                  [outfit("f0000001", "0x84533F51", [("ce4dee0e", "Base")]),
                   outfit("f0000002", "character", [("f0000001", "Base"), ("c679fde8", "Base"), ("0505c0fb", "Base"), base]),
                   outfit("f0000003", "0x4F31C2D3", [("f0000001", "Base"), ("98a3197b", "Base"), ("c679fde8", "Base"), base]),
                   outfit("f0000004", "character", [("98a3197b", "Base"), ("c679fde8", "Base")])])


def sample(first="model", more=()):
    return xml([*more,
        record("ee000001", variants=[variant("Base", nm(SHORTS), first=first)]),
        record("ee000002", variants=[variant("Base", nm(TANK), first=first), variant("0x0CA9532A", nm(TANK_ALT), first=first)]),
        record("c679fde8", "ee000001", "c0c0c0c0"),
        record("0505c0fb", "ee000002", "c1c1c1c1"),
        record("aa000001", variants=[variant("Base", nm(HOODIE), first=first), variant("0x0CA9532A", nm(HOODIE_ALT), first=first), variant("0x612D31EA", NONE, first=first)]),
        record("aa000002", variants=[variant("Base", nm(HOODIE), colour="5555555555555555", first=first)]),
        record("aa000003", parent="bb00000f", variants=[variant("Base", nm(SHIRT), hides=(), first=first)]),
        record("98a3197b", "aa000001", "c0c0c0c0"),
        record("31b04eab", "aa000002", "d0d0d0d0"),
        record("cc000001", "98a3197b", "e0e0e0e0"),
        record("dd000001", "aa000003", "f0f0f0f0"),
        record("aa00000a", variants=[variant("Base", nm(MASK), hides=(("0xC31870ED", "f" * 64),), asks=["0x612D31EA", "0xB7D41D28", "0x337B1E77"], first=first)]),
        record("0a5c0001", "aa00000a", "c0c0c0c0")])
