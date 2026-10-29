"""One-time model download. Speech inference never makes remote API calls."""
import os
from pathlib import Path
from .model_paths import asr_model_path


def prepare():
    from faster_whisper.utils import download_model
    Path(os.environ.get('ARGOS_PACKAGE_DIR', '/models/argos')).mkdir(parents=True, exist_ok=True)
    from argostranslate import package

    asr_dir = asr_model_path()
    asr_dir.mkdir(parents=True, exist_ok=True)
    if not (asr_dir / 'model.bin').exists():
        size = os.environ.get('ASR_MODEL', 'small')
        print('Downloading open ASR checkpoint:', size, flush=True)
        # Model download is a setup action; generation is entirely offline.
        download_model(size, output_dir=str(asr_dir))
    if os.environ.get('TRANSLATION_ENGINE', 'argos') == 'indictrans2':
        print('Argos packages skipped because optional IndicTrans2 was selected.', flush=True)
        return
    installed = {(p.from_code, p.to_code) for p in package.get_installed_packages()}
    if {('en','hi'), ('hi','en')} - installed:
        package.update_package_index()
        available = package.get_available_packages()
        for a, b in [('en', 'hi'), ('hi', 'en')]:
            if (a, b) in installed:
                continue
            pkg = next((p for p in available if p.from_code == a and p.to_code == b), None)
            if not pkg:
                raise RuntimeError(f'Argos model {a}->{b} missing in published index')
            print('Downloading offline translation:', a, '->', b, flush=True)
            package.install_from_path(pkg.download())
    print('Local model assets ready.', flush=True)


if __name__ == '__main__':
    prepare()
