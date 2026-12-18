"""Words for the group games.

ANSWERS are hand-picked: common, gentle words that fit Avalon's calm night-sky mood, so a
round never hinges on an obscure word. Guesses are checked against the full dictionary in
assets/words.txt.gz (~100k English words, built from Hunspell en_US) plus British spellings.
"""
import gzip
import os

_HERE = os.path.dirname(os.path.abspath(__file__))

MOONWORD = {
    4: """calm moon star glow hope love soft rain wind tide wave leaf rose lily warm kind rest
          song sing home safe mist dawn dusk snow lake sand palm fern moss seed bird wing nest
          gift heal glad care hush poem word read book page wish sail boat path road hill rock
          cave tree wood fire lamp bell kiss hand hold hug face eyes smile? blue gold pink sage
          mint jade ruby pearl? dove swan deer wolf bear lion frog moth bees? silk wool lace
          rope knot milk honey? bake cake rice bean corn pear plum lime fig? tune note harp
          drum flute? play game team fair true pure deep wide tall half life time year days
          dream? calmly? sweet? light? night? cozy cosy? glow free open gate door room nook
          view west east north? south? cool mild fond dear""".split(),
    5: """dream light night stars quiet peace grace bliss heart smile laugh cloud storm rainy
          ocean river shore beach coral waves tides tidal? bloom petal roses lilac tulip daisy
          maple cedar birch willow? grove field meadow? creek brook stone pearl amber ivory
          honey sugar spice candy berry peach mango lemon olive apple grape cocoa toast bread
          crumb flame ember spark glow? lamps candle? torch shine gleam glint blush rosy?
          dusky misty foggy sunny windy snowy frost chill warmth? cozy? hugs? arms? hands
          voice music piano songs lyric? verse poems story novel diary paper quill? letter?
          trust faith brave proud happy merry jolly sweet tender? gentle? kind? warm? hopes
          wishes? heals? rests calms dawns dusks moons? orbit comet earth venus? mars? sky?
          skies space angel wings? feather? nests birds raven robin finch crane swans doves
          tiger otter koala panda horse sheep lambs fawns""".split(),
}

SCRAMBLE = {
    "🌙 night sky": """moonlight starlight midnight twilight galaxy comet planet eclipse lantern
                      shooting constellation stardust crescent nebula aurora heavens""".split(),
    "🌿 nature": """meadow willow blossom river forest garden sunrise sunset rainbow breeze ocean
                   island valley mountain waterfall seashore petals orchard lavender jasmine""".split(),
    "💭 feelings": """comfort gentle hopeful peaceful grateful tender wonder longing nostalgia
                     serene courage healing kindness patience calm warmth belonging blissful""".split(),
    "☕ cozy things": """blanket candle teacup cushion fireplace cocoa pillow sweater cinnamon
                       biscuit journal letter melody lullaby slippers""".split(),
}

# British spellings people in India commonly type (the base dictionary is American)
BRITISH = """colour colours coloured favourite favourites honour honours neighbour neighbours
             centre centres theatre theatres realise realised organise organised apologise
             behaviour flavour flavours humour labour rumour savour harbour armour metre litre
             travelled travelling cancelled grey jewellery cheque programme catalogue dialogue
             mum cosy defence licence practise analyse""".split()

_dictionary: set[str] | None = None    # built-in words (spell-check list + British + word bank)
_approved: set[str] | None = None      # words the owner added with /addword or the Add button


def dictionary() -> set[str]:
    global _dictionary
    if _dictionary is None:
        with gzip.open(os.path.join(_HERE, "assets", "words.txt.gz"), "rt", encoding="utf-8") as f:
            words = set(f.read().split())
        words.update(BRITISH)
        import wordbank
        for block in (wordbank.EASY, wordbank.MEDIUM, wordbank.HARD):
            words.update(w.lower() for w in block.split() if w.isalpha())
        _dictionary = words
    return _dictionary


def approved() -> set[str]:
    global _approved
    if _approved is None:
        import db
        _approved = set(db.approved_words())
    return _approved


def add_word(w: str) -> None:
    approved().add(w.lower())


def remove_word(w: str) -> None:
    """Undo an owner-added word (built-in words can't be removed)."""
    approved().discard(w.lower())


def is_word(w: str) -> bool:
    w = w.lower()
    return w in dictionary() or w in approved()


def _clean(words, length=None):
    out = []
    for w in words:
        w = w.strip("?").lower()
        if w and (length is None or len(w) == length) and is_word(w) and w not in out:
            out.append(w)
    return out


def moonword_answers(length: int) -> list[str]:
    return _clean(MOONWORD[length], length)


def scramble_answers() -> list[tuple[str, str]]:
    return [(cat, w) for cat, words in SCRAMBLE.items() for w in _clean(words) if 4 <= len(w) <= 10]
