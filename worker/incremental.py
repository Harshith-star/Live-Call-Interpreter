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
        # Optional second pass per language, e.g. RESCORE_EN=whisper-base.en.
        self.rescorers={}
        for lang in ('en','hi'):
            name=os.environ.get('RESCORE_'+lang.upper(),'')
            if name:
                from .rescore import Rescorer
                self.rescorers[lang]=Rescorer(name)
        self.ready=True

    def process_text(self,text,language,target,pcm=b''):
        rescorer=self.rescorers.get(language)
        rescored,rescore_ms=rescorer.transcribe(pcm,language) if rescorer and pcm else ('',0)
        vosk_text=text
        text=rescored or text  # keep the streamed Vosk text if the re-read is empty
        begin=time.perf_counter()
        translated=(self.translators[(language,target)].translate(text) if text and language!=target else text)
        return {'source_text':text,'translated':translated,'asr_ms':0,'rescore_ms':rescore_ms,
            'vosk_text':vosk_text,'mt_ms':round((time.perf_counter()-begin)*1000,2),
            'status':'ok' if text else 'empty_asr'}


class IncrementalSpeech:
    def __init__(self,model,vad=None):
        from vosk import KaldiRecognizer
        self.recognizer=KaldiRecognizer(model,16000)
        self.recognizer.SetWords(True)
        self.segmenter=Segmenter(vad or RecentSpeechVad())
        self.committed=[];self.partial='';self.asr_ms=0
        # The pause detector confirms speech up to ~1.4 s after it starts and keeps
        # only 200 ms before that, so a re-read would miss the first words. Keep
        # recent audio here (Vosk itself hears every frame) for the second pass.
        self.history=bytearray()
        self.lead_bytes=int(os.environ.get('RESCORE_LEAD_MS','1500'))*32

    def push(self,frame):
        self.history.extend(frame)
        if len(self.history)>12*32000:del self.history[:len(self.history)-12*32000]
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
            # Audio for an optional second-pass re-read: up to lead_bytes before the
            # detected start (never before the previous sentence ended), the voiced
            # part, and 200 ms; the endpoint's trailing silence adds no words.
            end=len(self.history)
            start=max(0,end-len(segment['pcm'])-self.lead_bytes)
            voiced_end=end-segment.get('trailing_silence_ms',0)*32
            segment['pcm']=bytes(self.history[start:min(end,voiced_end+6400)])
            self.history.clear()
            self.recognizer.Reset();self.committed=[];self.partial='';self.asr_ms=0
        return segments
