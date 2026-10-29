"""Opt-in IndicTrans2 CPU implementation; requires locally downloaded gated weights.

Never executes remote code while serving. The operator must first review, approve,
and install the two Hugging Face models through prepare_indictrans2.py.
"""
import os
from pathlib import Path

class IndicTrans2Translator:
    LANGS = {'en':'eng_Latn', 'hi':'hin_Deva'}
    def __init__(self):
        try:
            import torch
            from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
            from IndicTransToolkit.processor import IndicProcessor
        except ImportError as exc:
            raise RuntimeError('Install optional requirements-indictrans2.txt before selecting indictrans2') from exc
        torch.set_num_threads(int(os.environ.get('TORCH_NUM_THREADS', '2')))
        self.torch = torch
        self.processor = IndicProcessor(inference=True)
        self.direction_models = {}
        root = Path(os.environ.get('INDICTRANS2_MODELS_DIR', '/models/indictrans2'))
        for pair, name in [(('en','hi'),'en-indic'), (('hi','en'),'indic-en')]:
            folder = root / name
            if not (folder / 'config.json').exists():
                raise RuntimeError(f'Model {folder} missing; run prepare_indictrans2.py with gated HF access first')
            tok = AutoTokenizer.from_pretrained(str(folder), trust_remote_code=True, local_files_only=True)
            model = AutoModelForSeq2SeqLM.from_pretrained(str(folder), trust_remote_code=True,
                         local_files_only=True, torch_dtype=torch.float32).to('cpu').eval()
            self.direction_models[pair] = (tok, model)

    def translate(self, source_text, source_lang, target_lang):
        tokenizer, model = self.direction_models[(source_lang,target_lang)]
        text = self.processor.preprocess_batch([source_text], src_lang=self.LANGS[source_lang],
                           tgt_lang=self.LANGS[target_lang])
        inputs = tokenizer(text, padding=True, truncation=True, return_tensors='pt')
        with self.torch.inference_mode():
            gen = model.generate(**inputs, max_length=128, num_beams=2, use_cache=True)
        decoded = tokenizer.batch_decode(gen, skip_special_tokens=True, clean_up_tokenization_spaces=True)
        return self.processor.postprocess_batch(decoded, lang=self.LANGS[target_lang])[0]
