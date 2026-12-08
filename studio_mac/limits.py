"""The limits every part of the studio holds to.

Three numbers live here: the most reference pictures one request may
carry, the most LoRAs one request may carry, and the most characters one
picture may carry. The encoder of the Qwen family takes sixteen pictures
and no family takes more, so sixteen is the ceiling of the whole product.
Four LoRAs are enough for a look to be made of, and a fifth would only
fight the others. Characters share the reference-picture budget, so their
absolute ceiling is the same as the product-wide reference ceiling.

Two other numbers say how many pictures an edit may carry, and they are
not this one: the model says what it can take, and the operator says how
many this Mac will do. The smaller of the two is the limit, and the
families and the preferences are where those live.
"""

from __future__ import annotations

#: The most reference pictures one request may carry.
ABSOLUTE_MAX_REFERENCES = 16

#: The most LoRAs one request may carry.
ABSOLUTE_MAX_LORAS = 4

#: The most characters one picture may carry. The chosen engine's reference
#: budget is the effective limit for an individual request.
ABSOLUTE_MAX_CHARACTERS = ABSOLUTE_MAX_REFERENCES
