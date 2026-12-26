"""Implementation for imc_message_mask.sh; do not run directly.

Two passes: collect every name found in all messages into the map, then replace.
The map is TSV: label <TAB> original. The same original always gets the same label.
A label of "-" means "leave this word as it is". Originals are never printed.
"""
import json
import os
import re
import sys
import unicodedata

from sudachipy import dictionary, tokenizer
from wordfreq import zipf_frequency

MAP, KEEP, PEOPLE = sys.argv[1:4]
LABEL = re.compile(r"(〔[^〔〕]*〕)")
PATTERNS = (
    ("URL", re.compile(r"(?:https?|ftp|file)://[^\s〔〕、。）」]+|www\.[^\s〔〕、。）」]+", re.I)),
    ("メール", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.A)),
    ("場所", re.compile(r"\\\\[^\s〔〕、。]+|\b[A-Za-z]:\\[^\s〔〕、。]+|(?<![\w/])[~/][\w.-]+(?:/[\w.-]+)+")),
    ("ホスト", re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])|(?<![\w.-])(?:[A-Za-z0-9-]+\.)+(?:com|net|org|jp|io|dev|local|internal)(?![\w-])", re.I)),
    ("番号", re.compile(r"(?<!\d)0\d{1,4}[-(（ ]?\d{1,4}[-)） ]?\d{3,4}(?!\d)|(?<!\d)\d{7,}(?!\d)|(?<![A-Za-z0-9])[A-Z][A-Z0-9]+-\d+(?!\d)")),
)
PLACES = "霧ヶ浜 星見町 風待町 月見ヶ丘 白波町 若草台 鈴鳴市 花咲町 雪見野 夕凪町".split()
WORDS = "アカツキ ミナト コダマ ツバメ ホタル カワセミ スズラン ナギサ ヒグラシ ヤマビコ イナズマ サザナミ".split()
LATIN = "Alfa Bravo Delta Foxtrot Juliett Kilo Lima Oscar Quebec Romeo Sierra Tango Whiskey Yankee Zulu".split()
ASCII = re.compile(r"[A-Za-z][A-Za-z0-9_.+-]*[A-Za-z0-9]|[A-Za-z]")
KANA = dict(zip("アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワヲンガギグゲゴザジズゼゾダヂヅデドバビブベボパピプペポヴ",
                "a i u e o ka ki ku ke ko sa shi su se so ta chi tsu te to na ni nu ne no ha hi fu he ho ma mi mu me mo ya yu yo ra ri ru re ro wa o n "
                "ga gi gu ge go za ji zu ze zo da ji zu de do ba bi bu be bo pa pi pu pe po vu".split()))


def romaji(kana):
    """Hepburn without long vowels, as in most accounts: サトウ -> sato, リョウコ -> ryoko."""
    out = ""
    double = False
    for c in kana:
        if c in "ャュョ" and out.endswith("i"):
            y = {"ャ": "a", "ュ": "u", "ョ": "o"}[c]
            out = out[:-1] + (y if out[-3:-1] == "sh" or out[-3:-1] == "ch" or out[-2:-1] == "j" else "y" + y)
        elif c == "ッ":
            double = True
        elif c in KANA:
            out += (KANA[c][0] if double else "") + KANA[c]
            double = False
    return re.sub(r"ou|oo", "o", re.sub("uu", "u", out))


class Map:
    """original -> label. A label is 〔pseudonym〕, or 〔URL1〕 and so on for things that are not names."""

    def __init__(self, path, people, seen):
        self.path, self.labels, self.originals = path, {}, {}
        if os.path.exists(path):
            for number, line in enumerate(open(path, encoding="utf-8"), 1):
                cells = line.rstrip("\n").split("\t")
                if len(cells) != 2 or not all(cells):
                    raise SystemExit(f"imc_message_mask: line {number} of the map is not label<TAB>original")
                self.put(cells[1], cells[0])
        self.used = {l.strip("〔〕") for l in self.labels.values()}
        # A pseudonym that occurs in the real text would confuse the reader, so it is not used.
        free = lambda row: not any(part in seen for part in row if not part.isascii()) and row[1] not in seen
        self.people = [row for row in people if free(row)]
        self.pools = {k: [w for w in v if w.lower() not in seen] for k, v in (("地名", PLACES), ("語", WORDS), ("Latin", LATIN))}

    def put(self, original, label):
        # Zephyr and ZEPHYR are one name, so the key ignores case.
        self.labels[original.lower()] = label
        self.originals[original.lower()] = original

    def get(self, original):
        return self.labels.get(original.lower())

    def fresh(self, pool):
        """The first unused entry of a pool; after the last one, the pool again with 2, 3 ..."""
        n = 1
        while True:
            for entry in pool:
                name = entry if n == 1 else entry + str(n)
                if name not in self.used:
                    self.used.add(name)
                    return name
            n += 1

    def add(self, kind, original):
        if self.get(original) is None:
            if kind in ("地名", "語"):
                name = self.fresh(self.pools["Latin" if ASCII.fullmatch(original) else kind])
            else:
                name = self.fresh([kind + str(i) for i in range(1, 100000)])
            self.put(original, f"〔{name}〕")
        return self.get(original)

    def person(self):
        """An unused pseudonym as (family, family in Latin letters, given, given in Latin letters)."""
        n = 1
        while True:
            for row in self.people:
                row = row if n == 1 else [part + str(n) for part in row]
                if not self.used & {row[0], row[2]}:
                    self.used.update(row)
                    return row
            n += 1

    def save(self):
        temporary = self.path + ".tmp"
        with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            f.writelines(f"{label}\t{self.originals[key]}\n" for key, label in self.labels.items())
        os.replace(temporary, self.path)


def outside(text, function):
    """Apply function to the parts of text that are not labels yet."""
    return "".join(p if LABEL.fullmatch(p) else function(p) for p in LABEL.split(text))


def replacer(names):
    """Replace every known name at once, longest first. Case is ignored for Latin letters."""
    # One character is too short to replace everywhere; by_word() does it where it is a name.
    known = {o: l for o, l in names.labels.items() if l != "-" and len(o) > 1}
    if not known:
        return lambda text: text
    parts = []
    for o in sorted(known, key=len, reverse=True):
        p = re.escape(o)
        if re.match(r"[a-z0-9]", o):
            p = r"(?<![A-Za-z0-9])" + p
        if re.search(r"[a-z0-9]$", o):
            p += r"(?![A-Za-z0-9])"
        parts.append(p)
    pattern = re.compile("|".join(parts), re.I)
    return lambda text: outside(text, lambda part: pattern.sub(lambda m: known[m[0].lower()], part))


def main():
    # NFKC folds full-width letters and half-width kana, so one spelling is enough. Labels cannot be forged.
    norm = lambda s: unicodedata.normalize("NFKC", s or "").replace("〔", "[").replace("〕", "]")
    rows = [{**r, "text": norm(r["text"]), "from": " ".join(norm(r["from"]).split())} for r in json.load(sys.stdin)]
    keep = {norm(l).strip().lower() for l in open(KEEP, encoding="utf-8") if l.strip() and not l.startswith("#")}
    people = [l.rstrip("\n").split("\t") for l in open(PEOPLE, encoding="utf-8") if l.strip()]
    names = Map(MAP, people, "\n".join(r["text"] + "\n" + r["from"] for r in rows).lower())
    before = len(names.labels)
    sudachi, mode = dictionary.Dictionary().create(), tokenizer.Tokenizer.SplitMode.C

    def link(original, label, latin):
        """Map one written form of a name, and its spelling in Latin letters (@hayama), to a pseudonym."""
        if original.lower() in keep or names.get(original) is not None:
            return
        names.put(original, f"〔{latin if original.isascii() else label}〕")
        if not original.isascii():
            spelled = romaji("".join(m.reading_form() for m in sudachi.tokenize(original, mode)))
            # A short or everyday spelling (ito, mari) is replaced only after @.
            if spelled and names.get(spelled) is None and names.get("@" + spelled) is None:
                rare = len(spelled) >= 4 and zipf_frequency(spelled, "en") < 3.5
                names.put(spelled if rare else "@" + spelled, f"〔{latin}〕" if rare else f"〔@{latin}〕")

    def sender(full):
        """Give one pseudonym to all the forms in a display name such as 葉山 太郎 (Hayama Taro)."""
        if names.get(full) is not None:
            return
        family, family_latin, given, given_latin = names.person()
        names.put(full, f"〔{family} {given}〕")
        parts = [p for p in re.split(r"[\s()/,・@]+", full) if p]
        japanese, latin = [p for p in parts if not p.isascii()], [p for p in parts if p.isascii()]
        if len(japanese) == 1:
            pieces = [(m.surface(), m.part_of_speech()[3]) for m in sudachi.tokenize(japanese[0], mode)]
            if [k for _, k in pieces] == ["姓", "名"]:
                link(japanese[0], family + given, "")
                japanese = [w for w, _ in pieces]
        for i, part in enumerate(japanese):
            link(part, *((family, family_latin) if i == 0 else (given, given_latin)))
        for i, part in enumerate(latin):
            # Without a Japanese form to compare with, "Taro Hayama" order is assumed.
            if len(part) > 1:
                link(part, "", family_latin if i == len(latin) - 1 else given_latin)

    for r in rows:
        if r["from"]:
            sender(r["from"])

    def by_pattern(text):
        for kind, pattern in PATTERNS:
            text = outside(text, lambda part: pattern.sub(lambda m: m[0] if names.get(m[0]) == "-" else names.add(kind, m[0]), part))
        return text

    def kind_of(word, pos, unknown):
        if word.lower() in keep or names.get(word) == "-" or not re.search(r"[^\W\d_]", word):
            return None
        if ASCII.fullmatch(word):
            return None if len(word) == 1 or zipf_frequency(word, "en") >= 3 else "語"
        if pos[1] == "固有名詞":
            return {"地名": "地名", "人名": pos[3]}.get(pos[2], "語")
        return "語" if unknown and pos[0] == "名詞" else None

    def by_word(text):
        def one(part):
            out = []
            # Latin words are taken whole; Sudachi would cut Zephyr2 into Zephyr and 2.
            for piece in re.split(f"({ASCII.pattern})", part):
                if ASCII.fullmatch(piece):
                    tokens = [(piece, ("名詞", "", ""), False)]
                else:
                    # Sudachi takes at most 49149 bytes at once.
                    tokens = [(m.surface(), m.part_of_speech(), m.is_oov()) for i in range(0, len(piece), 10000)
                              for m in sudachi.tokenize(piece[i:i + 10000], mode)]
                for word, pos, unknown in tokens:
                    kind = kind_of(word, pos, unknown)
                    if not kind:
                        out.append(word)
                    elif kind in ("姓", "名", "一般"):
                        if names.get(word) is None:
                            family, family_latin, given, given_latin = names.person()
                            link(word, *((given, given_latin) if kind == "名" else (family, family_latin)))
                        out.append(names.get(word))
                    else:
                        out.append(names.add(kind, word))
            return "".join(out)
        return outside(text, one)

    texts = [by_pattern(r["text"]) for r in rows]
    known = replacer(names)
    texts = [by_word(known(t)) for t in texts]
    known = replacer(names)  # a name found in one message is replaced in all of them
    texts = [known(t) for t in texts]

    check = replacer(names)
    if any(check(t) != t for t in texts):
        raise SystemExit("imc_message_mask: a known name remains in the output; nothing was written")
    names.save()
    number = {r["id"]: str(i) for i, r in enumerate(rows, 1)}
    for i, (r, text) in enumerate(zip(rows, texts), 1):
        who = names.get(r["from"]) or "〔不明〕"
        reply = number.get(r["reply_to"], "?") if r["reply_to"] else ""
        print("\t".join((str(i), r["posted_at"][:16], reply, who if who != "-" else r["from"], text.replace("\t", " ").replace("\n", " "))))
    print(f"imc_message_mask: {len(rows)} messages, {len(names.labels)} names in the map ({len(names.labels) - before} new).", file=sys.stderr)


main()
