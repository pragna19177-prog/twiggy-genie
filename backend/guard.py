"""Reads safety rules and limits from what the user typed, using plain code (no AI)."""
import re

FOODS = {"peanut": ["peanut"], "peanuts": ["peanut"], "groundnut": ["peanut"],
         "groundnuts": ["peanut"], "dairy": ["dairy"], "milk": ["dairy"], "lactose": ["dairy"],
         "gluten": ["gluten"], "soy": ["soy"], "soya": ["soy"], "egg": ["egg"], "eggs": ["egg"],
         "shellfish": ["shellfish"], "tree nut": ["tree_nut"], "tree nuts": ["tree_nut"],
         "nut": ["peanut", "tree_nut"], "nuts": ["peanut", "tree_nut"]}
WORD = r"(tree nuts?|peanuts?|groundnuts?|nuts?|dairy|milk|lactose|gluten|soya?|eggs?|shellfish)"


def restrictions(text: str) -> tuple[set, str | None]:
    """Returns (allergens, diet) stated in a message. It can only make things stricter."""
    text = text.lower().replace("’", "'")
    words = []
    for pattern in (rf"\b(?:no|without|avoid)\s+{WORD}\b", rf"\b{WORD}[- ]free\b",
                    rf"\b{WORD}\s+allerg"):
        words += re.findall(pattern, text)
    for phrase in re.findall(r"\ballergic to ([^.!?;]+)", text):
        words += re.findall(rf"\b{WORD}\b", phrase)
    allergens = {a for word in words for a in FOODS[word]}

    plain = re.sub(r"\b(?:not|non)[- ]?(?:a )?(?:pure )?(?:veg(?:etarian)?|jain)\b", "", text)
    diet = None
    if re.search(r"\bjain\b", plain):
        diet = "jain"
    elif re.search(r"\b(?:vegetarian|pure veg|i am veg|i'm veg)\b", plain):
        diet = "veg"
    elif re.search(r"\beggetarian\b", plain):
        diet = "eggetarian"
    return allergens, diet


def limits(messages: list[str]) -> tuple[int | None, int | None]:
    """The latest 'under Rs N' and 'in N minutes' the user asked for."""
    price = minutes = None
    for text in messages:
        text = text.lower().replace(",", "")
        found = re.search(r"\b(?:under|below|less than|within|max|budget(?: of| is)?)\s*"
                          r"(?:rs\.?|₹|inr|rupees)?\s*(\d{2,6})\b(?!\s*min)", text)
        if found:
            price = int(found.group(1))
        found = re.search(r"\b(\d{1,3})\s*(?:min|mins|minutes)\b", text)
        if found:
            minutes = int(found.group(1))
    return price, minutes
