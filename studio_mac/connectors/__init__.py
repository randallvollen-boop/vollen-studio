"""The connector package.

Only the protocol and the transport-neutral result models are re-exported
here. The registry lives in ``studio_mac.registry``; importing it from this
package would close an import circle, because the registry imports the
protocol from here.
"""

from studio_mac.connectors.base import (
    Connector,
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)

__all__ = [
    "Connector",
    "FetchResult",
    "PollResult",
    "SubmitContext",
    "SubmitResult",
]
