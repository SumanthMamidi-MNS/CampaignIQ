import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main  # noqa: E402


def test_degraded_detects_llm_stage_fallbacks():
    assert main._degraded({"steps": [{"type": "fallback", "name": "compose"}]})
    assert main._degraded({"steps": [{"type": "fallback", "name": "interpret"}]})
    # deterministic fallbacks for required outputs or ignored pricing are not degraded LLM stages
    assert not main._degraded({"steps": [{"type": "fallback", "name": "required_proposed_test"}]})
    assert not main._degraded({"steps": [{"type": "llm", "name": "compose"}]})
    assert not main._degraded(None)
