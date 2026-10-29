"""Headless Chromium end-to-end PS1 phrase benchmark, including caption paint.

Creates two different 1:1 rooms when --calls=2. Browser audio is a programmatic
fake microphone carrying FLEURS WAV; both contexts run on the SAME TEST HOST
clock so timestamps are comparable. This is not a simulated 4G test.
"""
import argparse
import asyncio
import base64
import hashlib
import json
import time
import secrets
from pathlib import Path
from urllib.parse import urlparse
from playwright.async_api import async_playwright

PROBE = r'''(() => {
  window.__PS1_BENCH_MODE__=true;
  window.__ps1CaptionPaints=[];
  window.__ps1PhraseEnds=[];
  let ac, dest;
  const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async c => {
    if (!c.audio) return original(c);
    if (!ac) {ac = new AudioContext({sampleRate:48000});dest=ac.createMediaStreamDestination();}
    await ac.resume();
    return dest.stream;
  };
  window.__ps1TestSpeak=async ({wav,phrase_id})=>{
    if(!ac || !dest) throw Error('Fake microphone has not been initialized by the call');
    await ac.resume();
    const b=Uint8Array.from(atob(wav), x=>x.charCodeAt(0));
    const decoded=await ac.decodeAudioData(b.buffer);
    const source=ac.createBufferSource();source.buffer=decoded;source.connect(dest);
    return new Promise(resolve=>{
      source.onended=()=>{
        const out={phrase_id, phrase_end_ms:Date.now(), callback:'AudioBufferSourceNode.onended'};
        window.__ps1PhraseEnds.push(out);resolve(out);
      };
      source.start(ac.currentTime+0.15);
    });
  };
})();'''


def fixtures(path):
    root=Path(path)
    data=json.loads((root/'manifest.json').read_text(encoding='utf8'))
    for row in data:
        wave=root/row['file']
        if not wave.is_file():raise RuntimeError(f'Missing fixture: {wave}')
        if hashlib.sha256(wave.read_bytes()).hexdigest()!=row['sha256']:
            raise RuntimeError(f'Fixture changed: {wave}')
    return data


async def create_pair(browser, origin, language, room_index):
    # Browser contexts share the OS clock but not cookies / local storage.
    host_context=await browser.new_context(ignore_https_errors=True, permissions=['microphone'])
    guest_context=await browser.new_context(ignore_https_errors=True, permissions=['microphone'])
    for context in (host_context,guest_context): await context.add_init_script(script=PROBE)
    host=await host_context.new_page()
    guest=await guest_context.new_page()
    await host.goto(origin, wait_until='domcontentloaded')
    await register(host)
    await host.locator('#displayName').fill(f'fixture-sender-{room_index}')
    await host.locator(f'input[name=language][value={language}]').check()
    await host.locator('#start-button').click()
    await host.wait_for_selector('#connection-state:has-text("Connected")',timeout=45000)
    await host.locator('#invite-btn').click()
    invite=await host.locator('.invite-url').inner_text()
    assert invite.startswith(origin), 'Bad invite origin, check PS1_LAN_IP setting'
    await guest.goto(invite,wait_until='domcontentloaded')
    await register(guest)
    await guest.locator('#displayName').fill(f'fixture-listener-{room_index}')
    await guest.locator(f'input[name=language][value={"hi" if language=="en" else "en"}]').check()
    await guest.locator('#start-button').click()
    await guest.wait_for_selector('#connection-state:has-text("Connected")',timeout=45000)
    await guest.wait_for_function("document.querySelector('#partner-label')?.textContent.includes('Connected')", timeout=20000)
    await host.wait_for_function("document.querySelector('#partner-label')?.textContent.includes('Connected')", timeout=20000)
    # A connected audio call does not imply ASR models are ready.
    await host.wait_for_function("async () => { try { const r=await fetch('/api/health'); return (await r.json()).ai_status==='ready'; } catch { return false; } }", timeout=180000)
    return (host,guest,host_context,guest_context)


async def register(page):
    """Exercise the public signup and actual PoW, without an auth test bypass."""
    await page.locator('#auth-switch').click()
    await page.locator('#auth-name').fill('FLEURS benchmark')
    await page.locator('#auth-email').fill('fixture-'+secrets.token_hex(8)+'@example.test')
    await page.locator('#auth-password').fill(secrets.token_urlsafe(24))
    await page.locator('#auth-submit').click()
    await page.wait_for_selector('#displayName',timeout=60000)


async def run_room(room_index, pair, rows, root, trace, wait_seconds, out):
    host,guest,*_=pair
    direction = 'en-hi' if rows[0]['language']=='en' else 'hi-en'
    sender_identity=await host.evaluate('window.__ps1BenchSeatIdentity')
    for row in rows:
        wav=base64.b64encode((root/row['file']).read_bytes()).decode('ascii')
        before=await guest.evaluate('window.__ps1CaptionPaints.length')
        start=time.time()
        try:
            mark=await host.evaluate('window.__ps1TestSpeak',{'wav':wav,'phrase_id':row['phrase_id']})
            # Wait for a rendered FINAL caption subsequent to the fixture end.
            # Do not match first partial spoken halfway through a long utterance.
            try:
                await guest.wait_for_function('''([before,ended,speaker]) =>
                    window.__ps1CaptionPaints.slice(before).some(p=>p.is_final && p.paint_ms>=ended && p.speaker===speaker)
                ''',arg=[before,mark['phrase_end_ms'],sender_identity],timeout=int(wait_seconds*1000))
                events=await guest.evaluate('(before)=>window.__ps1CaptionPaints.slice(before)',before)
                valid=[e for e in events if e['is_final'] and e['paint_ms']>=mark['phrase_end_ms'] and e['speaker']==sender_identity]
                event=valid[0] if valid else None
            except Exception:
                event=None
            record={'phrase_id':f'room{room_index}_{row["phrase_id"]}', 'direction':direction,
                'room':room_index, 'phrase_end_ms':mark['phrase_end_ms'],
                'rendered_ms':event['paint_ms'] if event else None,
                'status':'ok' if event else 'missing',
                'caption_text':event.get('text','') if event else None,
                'source_text':event.get('source_text','') if event else None,
                'reference_transcript':row.get('transcript',''),
                'source_duration_ms':row['duration_ms'],
                'measurement':'AudioBufferSourceNode.onended -> second requestAnimationFrame after caption DOM insertion',
                'clock_basis':'two Chromium contexts running on one test-host OS clock'}
        except Exception as exc:
            record={'phrase_id':f'room{room_index}_{row["phrase_id"]}', 'direction':direction,
               'room':room_index,'phrase_end_ms':None,'rendered_ms':None,
               'status':'test_error','error':str(exc)[:200]}
        trace.append(record)
        with out.open('a',encoding='utf-8') as saved:
            saved.write(json.dumps(record,ensure_ascii=False)+'\n')
        print(record['phrase_id'],record['status'],('%.0f ms'%(record['rendered_ms']-record['phrase_end_ms']))
            if record.get('rendered_ms') and record.get('phrase_end_ms') else '', flush=True)
        await asyncio.sleep(.55)


async def run(args):
    assert args.calls in (1,2)
    rows=fixtures(args.fixtures)
    groups={'en':[r for r in rows if r['language']=='en'],'hi':[r for r in rows if r['language']=='hi']}
    if not all(groups.values()):raise RuntimeError('Need en and hi fixtures in manifest')
    root=Path(args.fixtures)
    out=Path(args.out)
    out.parent.mkdir(parents=True,exist_ok=True)
    trace=[]
    out.write_text('',encoding='utf-8')
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=not args.headed,
            args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required',
                  '--disable-background-timer-throttling', '--disable-renderer-backgrounding',
                  '--disable-backgrounding-occluded-windows'])
        pairs=[]
        try:
            for i in range(args.calls):
                lang='en' if i%2==0 else 'hi'
                pairs.append(await create_pair(browser,args.url.rstrip('/'),lang,i))
            if args.calls==1:
                # Reverse bilingual direction within one room by using guest as source after host.
                await run_room(0,pairs[0],groups['en'],root,trace,args.timeout,out)
                guest_sender=(pairs[0][1],pairs[0][0],*pairs[0][2:])
                await run_room(0,guest_sender,groups['hi'],root,trace,args.timeout,out)
            else:
                await asyncio.gather(run_room(0,pairs[0],groups['en'],root,trace,args.timeout,out),
                                     run_room(1,pairs[1],groups['hi'],root,trace,args.timeout,out))
        finally:
            for pair in pairs:
                for context in pair[2:]:await context.close()
            await browser.close()
    with out.open('w',encoding='utf8') as f:
        for event in trace: f.write(json.dumps(event,ensure_ascii=False)+'\n')
    from analyze_caption_trace import summarize
    summary=summarize(trace)
    (out.parent/(out.stem+'_summary.json')).write_text(json.dumps(summary,indent=2),encoding='utf8')
    print('\nSaved',out, '\nSUMMARY',json.dumps(summary,indent=2))
    if summary['submitted']<100 or summary['missing'] or summary['invalid'] or summary['p95_ms'] is None:
        raise SystemExit('Benchmark incomplete/missing results; inspect trace and logs')


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--url',required=True,help='HTTPS URL reachable from benchmark machine')
    ap.add_argument('--fixtures',default='benchmark-fixtures')
    ap.add_argument('--out',default='results/browser_trace.jsonl')
    ap.add_argument('--calls',type=int,choices=[1,2],default=2)
    ap.add_argument('--timeout',type=float,default=9.0)
    ap.add_argument('--headed',action='store_true')
    asyncio.run(run(ap.parse_args()))

if __name__=='__main__':main()
