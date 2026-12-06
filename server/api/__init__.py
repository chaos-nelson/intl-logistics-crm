"""Import all route modules so their decorators register against the router."""
from . import auth  # noqa: F401
from . import users  # noqa: F401
from . import customers  # noqa: F401
from . import trade  # noqa: F401
from . import tasks  # noqa: F401
from . import reports  # noqa: F401
from . import system  # noqa: F401
from . import excel  # noqa: F401
