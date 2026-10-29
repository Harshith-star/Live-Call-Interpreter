"""Continuous speech recognition, followed by one translation per final segment."""
import json
import logging
import os
import time
import uuid
from pathlib import Path
from .inference import configure_argos_offline
from .segmentation import Segmenter
from .speech_detection import RecentSpeechVad


class IncrementalModels:
    def __init__(self):
        from vosk import Model,SetLogLevel
        from argostranslate.translate import get_installed_languages
        SetLogLevel(-1)
        self.ready=False;self.error=None;self.engine='argos';self.translators={}
        root=Path(os.environ.get('STREAMING_MODEL_ROOT','/models/streaming'))
        names={'en':os.environ.get('VOSK_MODEL_EN','vosk-model-small-en-us-0.15'),
               'hi':os.environ.get('VOSK_MODEL_HI','vosk-model-small-hi-0.22')}
        self.speech={lang:Model(str(root/name)) for lang,name in names.items()}
        logging.getLogger('argostranslate.utils').setLevel(logging.WARNING)
        languages={lang.code:lang for lang in get_installed_languages()}
        for src,dst,text in [('en','hi','Hello.'),('hi','en','नमस्ते।')]:
            translation=languages[src].get_translation(languages[dst])
            configure_argos_offline(translation)
            self.translators[(src,dst)]=translation
            translation.translate(text)
        self.ready=True

    def process_text(self,text,language,target):
        begin=time.perf_counter()
        translated=(self.translators[(language,target)].translate(text) if text and language!=target else text)
        return {'source_text':text,'translated':translated,'asr_ms':0,
            'mt_ms':round((time.perf_counter()-begin)*1000,2),
            'status':'ok' if text else 'empty_asr'}


class IncrementalSpeech:
    def __init__(self,model,vad=None):
        from vosk import KaldiRecognizer
        self.recognizer=KaldiRecognizer(model,16000)
        self.recognizer.SetWords(True)
        self.segmenter=Segmenter(vad or RecentSpeechVad())
        self.committed=[];self.partial='';self.asr_ms=0

    def push(self,frame):
        begin=time.perf_counter()
        if self.recognizer.AcceptWaveform(frame):
            self.committed.append(json.loads(self.recognizer.Result()).get('text',''))
        else:
            self.partial=' '.join(self.committed+[json.loads(self.recognizer.PartialResult()).get('partial','')]).strip()
        self.asr_ms+=(time.perf_counter()-begin)*1000
        segments=self.segmenter.push(frame)
        for segment in segments:
            begin=time.perf_counter()
            end=json.loads(self.recognizer.FinalResult()).get('text','')
            segment['source_text']=' '.join(self.committed+[end]).strip()
            segment['asr_ms']=round(self.asr_ms+(time.perf_counter()-begin)*1000,2)
            # Audio has already been decoded; only finalized text enters MT.
            segment['pcm']=b''
            self.recognizer.Reset();self.committed=[];self.partial='';self.asr_ms=0
        return segments
