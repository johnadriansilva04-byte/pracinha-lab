import os
import sys

_p = os.path.dirname(os.path.abspath(__file__))
while _p != "/" and not os.path.isdir(os.path.join(_p, "webcore")):
    _p = os.path.dirname(_p)
sys.path.insert(0, _p)

from webcore.vercel import handler as _Base


class handler(_Base):
    """Entrypoint exigido pela runtime Python da Vercel."""
