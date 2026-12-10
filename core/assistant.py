"""The "Help me choose" assistant. No AI service and no cost: it reads a plain message such as
"lunch, 800 bob for 3 of us", then builds dish combinations from the restaurant's real menu."""

import itertools
import re

MEALS = {
    "breakfast": ["breakfast", "brunch", "kiamsha kinywa", "kifungua kinywa", "morning", "asubuhi"],
    "lunch": ["lunch", "lunchtime", "chakula cha mchana", "mchana", "afternoon"],
    "supper": ["supper", "dinner", "chakula cha jioni", "jioni", "usiku", "evening", "night"],
    "snack": ["snack", "snacks", "vitafunio", "vitafunwa", "light bite", "something small", "a bite"],
}
NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
CURRENCY = r"(?:bob|bo|sh|shs|ksh|kes|kshs|shillings?|/=|bucks?|mathao)"
GREETING = re.compile(r"^\s*(hi|hello|hey|habari|mambo|sasa|niaje|vipi|jambo|good (morning|afternoon|evening))\b")
MORE = re.compile(r"\b(more|another|others?|different|else|zingine|nyingine|tena)\b")
LOWER = re.compile(r"\b(smaller|lower|less|cheaper|cheap|ndogo)\b")
MAX_BUDGET = 100000
MAX_PEOPLE = 20


def parse_message(text):
    """Pull the meal, budget, party size and 'each or total' out of free text."""
    t = " " + re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.lower()) + " "
    found = {"meal": None, "budget": None, "people": None, "per_person": None, "more": bool(MORE.search(t))}

    # meal: the earliest word that names one
    best = None
    for meal, words in MEALS.items():
        for w in words:
            m = re.search(r"\b" + re.escape(w) + r"\b", t)
            if m and (best is None or m.start() < best[0]):
                best = (m.start(), meal)
    if best:
        found["meal"] = best[1]

    # party size, removed from the text so it is not mistaken for the budget
    people_patterns = [
        r"(?:we are|we're|we r|there are|there's|table of|party of|group of|kwa watu|watu)\s+(\d{1,2})\b(?!\s*(?:k\b|" + CURRENCY + r"))",
        r"\bfor\s+(\d{1,2})\b(?!\s*(?:k\b|" + CURRENCY + r"|\d))",
        r"(\d{1,2})\s*(?:people|persons|person|pax|of us|guests|watu|adults|heads)\b",
    ]
    for pat in people_patterns:
        m = re.search(pat, t)
        if m and 1 <= int(m.group(1)) <= MAX_PEOPLE:
            found["people"] = int(m.group(1))
            t = t[: m.start()] + " " + t[m.end():]
            break
    if found["people"] is None:
        m = re.search(r"\b(" + "|".join(NUMBER_WORDS) + r")\b\s*(?:of us|people|persons|pax|guests|watu)", t)
        if m:
            found["people"] = NUMBER_WORDS[m.group(1)]
            t = t[: m.start()] + " " + t[m.end():]
        elif re.search(r"\b(just me|myself|by myself|alone|solo|only me)\b", t):
            found["people"] = 1
        elif re.search(r"\b(me and (?:my|a) \w+|the two of us|couple)\b", t):
            found["people"] = 2

    # budget: prefer a number with a currency word or "k", otherwise the largest sensible number
    budget = None
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*k\b", t):
        budget = int(float(m.group(1)) * 1000)
        break
    if budget is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*" + CURRENCY, t) or re.search(r"\b(?:ksh|kes|sh|shs)\.?\s*(\d+(?:\.\d+)?)", t)
        if m:
            budget = int(float(m.group(1)))
    if budget is None:
        nums = [int(float(n)) for n in re.findall(r"\d+(?:\.\d+)?", t)]
        nums = [n for n in nums if n >= 20]
        if nums:
            budget = max(nums)
    if budget is not None and 0 < budget <= MAX_BUDGET:
        found["budget"] = budget

    if re.search(r"\b(each|per person|per head|a head|apiece|one each|kila mtu|pp)\b", t):
        found["per_person"] = True
    elif re.search(r"\b(total|in total|altogether|all together|combined|jumla|for all|all of us|between us|for the table|whole table)\b", t):
        found["per_person"] = False
    return found


def combos_for(items, budget, limit=9):
    """Up to `limit` dish combinations (1 to 3 dishes) that fit `budget`, varied and well filled.
    `items` is a list of dicts with id, name, price, category and tagged (True when the dish is
    marked for this meal, False when it is an any-time dish)."""
    items = sorted((i for i in items if 0 < i["price"] <= budget), key=lambda i: i["price"])[:60]
    scored = []
    for size in (1, 2, 3):
        for combo in itertools.combinations(items, size):
            total = sum(i["price"] for i in combo)
            if total > budget:
                continue
            fill = total / budget
            repeats = size - len({i["category"] for i in combo})  # two mains, two drinks...
            score = fill + (0.05 if size == 2 else 0) - (0.08 if size == 3 else 0) - 0.3 * repeats
            if not any(i.get("tagged") for i in combo):
                score -= 0.6  # a drink or side on its own is not a meal
            if fill < 0.4:
                score -= 1  # only as a last resort
            scored.append((score, total, combo))
    if any(any(i.get("tagged") for i in combo) for _, _, combo in scored):
        scored = [row for row in scored if any(i.get("tagged") for i in row[2])]
    scored.sort(key=lambda s: (-s[0], s[1]))
    chosen, used_mains = [], set()
    for score, total, combo in scored:
        if score <= 0 and chosen:
            break
        main = max(combo, key=lambda i: i["price"])["id"]
        if main in used_mains:
            continue
        used_mains.add(main)
        chosen.append((total, combo))
        if len(chosen) >= limit:
            break
    return chosen


def ask_budget(ctx, text):
    return {"reply": text, "quick_replies": ["KES 200", "KES 300", "KES 500", "KES 1000"], "context": ctx, "suggestions": []}


def reply_for(menu_items, message, context):
    """menu_items: available MenuItem objects. Returns the JSON for the chat."""
    ctx = {k: context.get(k) for k in ("meal", "budget", "people", "per_person", "page")}
    ctx["page"] = int(ctx.get("page") or 0)
    parsed = parse_message(message)

    if LOWER.search(message.lower()) and parsed["budget"] is None:
        ctx["budget"] = None
        ctx["page"] = 0
        return ask_budget(ctx, "Sure. What's your new budget?")

    new_info = any(parsed[k] is not None for k in ("meal", "budget", "people", "per_person"))
    for k in ("meal", "budget", "people", "per_person"):
        if parsed[k] is not None:
            ctx[k] = parsed[k]
    if new_info:
        ctx["page"] = 0
    elif parsed["more"] and ctx.get("budget") and ctx.get("meal"):
        ctx["page"] += 1

    def ask(text, chips=None):
        return {"reply": text, "quick_replies": chips or [], "context": ctx, "suggestions": []}

    if not new_info and not parsed["more"] and not (ctx.get("budget") or ctx.get("meal")):
        if GREETING.match(message.lower()):
            return ask("Karibu! Tell me the meal and your budget, for example: lunch, 800 bob for 3 of us.",
                       ["Breakfast", "Lunch", "Supper", "Snack"])
        return ask("I can suggest dishes from today's menu. Which meal is it, and what's your budget? "
                   "For example: supper, 1,200 bob.", ["Breakfast", "Lunch", "Supper", "Snack"])

    if not ctx.get("meal") and not ctx.get("budget"):
        return ask("Which meal is it, and what's your budget?", ["Breakfast", "Lunch", "Supper", "Snack"])
    if not ctx.get("meal"):
        return ask("Which meal are you having?", ["Breakfast", "Lunch", "Supper", "Snack"])
    if not ctx.get("budget"):
        return ask("What's your budget? You can say something like 500 or 1k.", ["KES 300", "KES 500", "KES 1000", "KES 1500"])
    people = ctx.get("people") or 1
    if people > 1 and ctx.get("per_person") is None:
        return ask(f"Is KES {ctx['budget']:,} for all {people} of you, or for each person?", ["For all of us", "Each"])

    meal, budget = ctx["meal"], int(ctx["budget"])
    per_person_budget = budget if (people == 1 or ctx["per_person"]) else budget // people
    pool = [
        {"id": i.id, "name": i.name, "price": i.price, "category": i.category, "emoji": i.emoji, "tagged": meal in i.meals()}
        for i in menu_items
        if not i.meals() or meal in i.meals()
    ]
    options = combos_for(pool, per_person_budget)
    if not options:
        cheapest = min(pool, key=lambda i: i["price"]) if pool else None
        if cheapest:
            return ask(f"Nothing for {meal} fits KES {per_person_budget:,}{' each' if people > 1 else ''}. "
                       f"The cheapest is {cheapest['name']} at KES {cheapest['price']:,}. Try a bigger budget?",
                       ["KES 500", "KES 1000"])
        return ask(f"I don't have anything marked for {meal} today. Please ask your waiter.")

    page = ctx["page"]
    start = (page * 3) % max(len(options), 1)
    shown = (options[start:start + 3]) or options[:3]
    wrapped = parsed["more"] and not new_info and (page * 3 >= len(options))
    if wrapped:
        ctx["page"] = 0
        start = 0
        shown = options[:3]
    suggestions = []
    for n, (total, combo) in enumerate(shown, 1):
        suggestions.append({
            "label": f"Idea {start + n}",
            "total": total * people,
            "items": [
                {"menu_item_id": i["id"], "name": i["name"], "emoji": i["emoji"], "price": i["price"], "qty": people}
                for i in combo
            ],
        })
    who = f"for {people} (KES {per_person_budget:,} each)" if people > 1 else f"under KES {budget:,}"
    reply = ("That's everything that fits, so here they are again. " if wrapped else "") + f"Here {'are' if len(suggestions) > 1 else 'is'} {len(suggestions)} idea{'s' if len(suggestions) > 1 else ''} for {meal} {who}."
    chips = (["Show me more"] if len(options) > 3 else []) + ["A smaller budget"]
    return {"reply": reply, "quick_replies": chips, "context": ctx, "suggestions": suggestions}
