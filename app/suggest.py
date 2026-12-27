# -*- coding: utf-8 -*-
"""
اقتراحات محلية: مين شبه مين، ومين اتذكر جوه كلام مين. مقارنة كلمات على الجهاز بس، من غير AI ولا إنترنت.

دوال صافية: تاخد نصوص وترجّع أزواج، ولا تقرا ملفات ولا تكتب. القرار نفسه (ربط أو دمج أو رفض) في hub.py.
- الكلمة النادرة وزنها أعلى: «gitleaks» في مهمتين أهم من «إصلاح» في خمسين.
- الأرقام بتفرّق: «إصدار 1.8» و«إصدار 1.9» متشابهين، بس مش مكررين.
"""
import math
import re

DUPLICATE, SIMILAR, INSIDE = .62, .25, .55          # نسبة الكلام المشترك بين البندين، وINSIDE: القصير كله تقريباً جوه الطويل
MIN_SHARED = 3                   # أقل من كده صدفة
_WORD = re.compile(r"[^\W_]+")
_ID = re.compile(r"(?<![\w-])(?:PR|[TIMR])-\d{1,6}(?![\w-])")
# بعد hub.norm: من غير همزات، والتاء المربوطة هاء
_STOP = set("""في من علي الي عن مع او ام ان لو ده دي دا كل مش لا ما هو هي اللي الي بس كده بعد قبل عشان لحد ايه ازاي بتاع بتاعه هل اي ثم تم كان
يكون هيكون بين عند غير بدون لما لكن حاجه حاجات واحد نفس جديد جديده كمان دلوقتي ولا وفي ومن وعلي the a an of to in on for and or with is are be from by at as it this that not no""".split())


def _stem(word):
    """تخفيف بسيط: «والمهام» و«المهام» و«مهام» كلمة واحدة."""
    if not "\u0600" <= word[0] <= "\u06ff":
        return word
    for head in ("وال", "بال", "فال", "كال", "لل", "ال"):
        if word.startswith(head) and len(word) - len(head) >= 3:
            word = word[len(head):]
            break
    for tail in ("ات", "ها", "ين", "ون", "ه"):
        if word.endswith(tail) and len(word) - len(tail) >= 3:
            return word[:-len(tail)]
    return word


def _bag(text):
    """(الأصل ➔ الكلمة زي ما اتكتبت، والأرقام لوحدها)"""
    words, numbers = {}, set()
    for w in _WORD.findall(text):
        if any(c.isdigit() for c in w):
            numbers.add(w)
        elif len(w) > 1 and w not in _STOP:
            words.setdefault(_stem(w), w)
    return words, numbers


def pairs(docs, known=()):
    """docs: [{"id", "title" (بعد hub.norm), "body" (الكلام كله، زي ما هو), "live"}]. known: أرقام ينفع تتذكر وهي مش في docs.
    ترجع [{"a", "b", "why": duplicate|mention|similar, "score", "words"}] والأقوى الأول. لازم طرف واحد على الأقل لسه شغال."""
    bags = {d["id"]: _bag(d["title"]) for d in docs}
    known_words = {w for words, _ in bags.values() for w in words}
    for i, (words, numbers) in bags.items():     # «لموقع» و«وموقع» هما «موقع»، بس لو «موقع» نفسها مكتوبة في بند. وإلا «وصفة» تبقى «صفة»
        bags[i] = {(s if w[0] in "ولب" and len(w) > 3 and (s := _stem(w[1:])) in known_words else w): said for w, said in words.items()}, numbers
    live = {d["id"]: d["live"] for d in docs}
    holders = {}
    for i, (words, _) in bags.items():
        for w in words:
            holders.setdefault(w, []).append(i)
    weight = {w: math.log(1 + len(docs) / len(ids)) for w, ids in holders.items()}
    total = {i: sum(weight[w] for w in words) for i, (words, _) in bags.items()}
    order, shared, out = {i: n for n, i in enumerate(bags)}, {}, {}
    common = max(12, len(docs) // 6)             # كلمة في سدس البنود مابتفرّقش، وتجاهلها هنا بيخلي المقارنة سريعة
    for w, ids in holders.items():
        if len(ids) <= common:
            for n, a in enumerate(ids):
                for b in ids[n + 1:]:
                    if live[a] or live[b]:
                        shared.setdefault((a, b), []).append(w)
    for (a, b), rare in shared.items():
        both = bags[a][0].keys() & bags[b][0].keys()
        got = sum(weight[w] for w in both)
        score, inside = got / (total[a] + total[b] - got), got / min(total[a], total[b])
        same = score >= DUPLICATE and len(both) > 1 and bags[a][1] == bags[b][1]
        if same or (len(both) >= MIN_SHARED and (score >= SIMILAR or inside >= INSIDE)):
            top = sorted(both, key=lambda w: -weight[w])[:6]
            out[a, b] = {"a": a, "b": b, "why": "duplicate" if same else "similar", "score": round(max(score, inside * .8), 3), "words": [bags[a][0][w] for w in top]}
    ids = {*bags, *known}
    for d in docs:
        for other in {*_ID.findall(d["body"])} & ids - {d["id"]}:
            if not (d["live"] or live.get(other)):
                continue
            key = (d["id"], other) if other not in order or order[d["id"]] < order[other] else (other, d["id"])
            if out.get(key, {}).get("why") != "duplicate":
                out[key] = {"a": d["id"], "b": other, "why": "mention", "score": 1, "words": []}
    rank = {"duplicate": 0, "mention": 1, "similar": 2}
    return sorted(out.values(), key=lambda x: (rank[x["why"]], -x["score"], str(x["a"]), str(x["b"])))
