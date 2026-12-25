"""Decides in code whether a chat message is a clear yes to a preview.

The message must contain an agreement, and every other word must be harmless filler. Any word we do
not know ("teekha", "two", "but") means the user may want something else, so Genie asks again.
"""

import re

YES = re.compile(
    r"^(yes|yess+|y|yep|yeah|yup|ya|ok|okay|sure|confirm|confirmed|proceed|perfect|absolutely|"
    r"ha+n?|haanji|ji|bilkul|हाँ|हां|जी)$"
)
YES_PHRASES = (
    "go ahead", "go for it", "do it", "place it", "place order", "place the order",
    "place my order", "order it", "book it", "theek hai", "thik hai", "kar do", "kardo",
    "kar dijiye", "mangwa do", "manga do", "ठीक है", "कर दो",
)  # fmt: skip
FILLER = set(
    "please pls thanks thank you genie the this that it my order for me now great good looks "
    "sounds all fine and bhai yaar abhi isko ise".split()
)
KNOWN = FILLER | {word for phrase in YES_PHRASES for word in phrase.split()}


def is_clear_yes(message: str) -> bool:
    if "?" in message:
        return False
    words = [w.strip(".,!।'\"") for w in message.lower().split()]
    words = [w for w in words if w]
    text = " ".join(words)
    if "do kar" in text:  # "do kar do" is "make it two"
        return False
    agrees = any(YES.match(w) for w in words) or any(
        f" {phrase} " in f" {text} " for phrase in YES_PHRASES
    )
    return agrees and all(w in KNOWN or YES.match(w) for w in words)
