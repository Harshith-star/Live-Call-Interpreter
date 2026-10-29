"""Keep each ASR checkpoint in its own cache directory."""
import os
from pathlib import Path


def asr_model_path():
    size = os.environ.get('ASR_MODEL', 'small')
    explicit = os.environ.get('ASR_MODEL_PATH')
    if explicit:
        return Path(explicit)
    return Path('/models') / ('asr-' + size.replace('/', '--'))
