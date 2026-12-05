"""Control plane of the factory: model routing and the OpenSpec task state machine."""

import os
from typing import Final

# litellm fetches its model cost map from GitHub when it is first imported, unless this
# variable is "true". Set it here, before any orchestrator module imports litellm, so
# neither the tests nor the dry-run CLI make that request. An explicit value wins.
LITELLM_LOCAL_COST_MAP_ENV: Final = "LITELLM_LOCAL_MODEL_COST_MAP"
os.environ.setdefault(LITELLM_LOCAL_COST_MAP_ENV, "True")
