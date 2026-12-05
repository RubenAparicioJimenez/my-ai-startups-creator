"""Shared pytest setup.

pytest loads this module before it collects any test module. Importing the `orchestrator`
package here sets LITELLM_LOCAL_MODEL_COST_MAP before a test module imports litellm, so
litellm loads its bundled model cost map instead of fetching it over the network.
"""

import importlib

importlib.import_module("orchestrator")
