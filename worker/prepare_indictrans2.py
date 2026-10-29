"""Optional one-time gated model installation. Never use inside inference loop."""
from pathlib import Path
import os
from huggingface_hub import snapshot_download

root=Path(os.environ.get('INDICTRANS2_MODELS_DIR','/models/indictrans2'))
for short, repo in [('en-indic','ai4bharat/indictrans2-en-indic-dist-200M'),
                    ('indic-en','ai4bharat/indictrans2-indic-en-dist-200M')]:
    print('Downloading', repo, '(requires approved Hugging Face access)', flush=True)
    snapshot_download(repo_id=repo, local_dir=str(root/short))
print('IndicTrans2 local weights ready')
