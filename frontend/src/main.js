import { Room, RoomEvent, Track } from 'livekit-client';
import { createIcons, ArrowUpRight, AudioLines, Check, CheckCheck, ChevronDown, CircleHelp, Copy, Headphones, Link2, Mic, MicOff, Radio, ShieldCheck, Square, Volume2, Wifi, WifiOff, X } from 'lucide';
import './style.css';
import { Telemetry } from './telemetry.js';
import { getAccount, currentAccount, showLogin, signOut, securityCheck } from './auth.js';

const icons = { ArrowUpRight, AudioLines, Check, CheckCheck, ChevronDown, CircleHelp, Copy, Headphones, Link2, Mic, MicOff, Radio, ShieldCheck, Square, Volume2, Wifi, WifiOff, X };
const app = document.querySelector('#app');
let room = null, identity = '', roomId = '', session = '', inviteUrl = '', joinedAt = 0;
let isMuted = false, status = 'offline', connectedUsers = 0, language = 'en';
let captions = [], seen = new Set(), seqBySpeaker = new Map(), inviteSecret = '';
let healthTicker = null, diagnosticsTicker = null, reconnectStarted = 0;
let connectionEpoch = 0, retryActive = false;
const telemetry = new Telemetry(() => ({roomId,session}));
const qs = new URLSearchParams(location.search);
const expectedRoom = qs.get('room');
if(expectedRoom)inviteSecret=sessionStorage.getItem('ps1:invite:'+expectedRoom)||'';
if (location.hash.startsWith('#invite=')) {
  inviteSecret = decodeURIComponent(location.hash.slice(8));
  if(expectedRoom)sessionStorage.setItem('ps1:invite:'+expectedRoom,inviteSecret);
  history.replaceState({}, '', location.pathname + location.search);
}
const langLabel = {en:'English', hi:'हिन्दी'};
const escapeHtml = s => String(s ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const icon = (name, size=18) => `<i data-lucide="${name}" width="${size}" height="${size}"></i>`;
function mountIcons(){createIcons({icons, attrs:{'stroke-width':1.7}});}
function buttonContent(text, iconName){return `${text} ${icon(iconName, 18)}`;}
function apiError(err){return err?.message ?? 'Something went wrong';}
async function post(url, body){
  const res=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const data=await res.json().catch(()=>({}));
  if(!res.ok) throw new Error(typeof data.detail==='string' ? ({room_full:'This room already has two people.',server_busy:'Both translation slots are occupied. Please try again later.',session_revoked:'Your previous session is no longer active.',invalid_invite:'Invitation is invalid or expired.',room_expired_or_missing:'This room has ended or expired.'}[data.detail] || data.detail) : 'Request failed');
  return data;
}
function landing(){
  if(!currentAccount())return showLogin(app,landing);
  const joining=Boolean(expectedRoom);
  const saved=expectedRoom&&JSON.parse(sessionStorage.getItem('ps1:'+expectedRoom)||'null');
  app.innerHTML=`<div class="shell">
    <header class="topbar"><a class="brand" href="/" aria-label="Interline home"><span class="brand-mark">I<span>↔</span></span><b>interline<span class="brand-dot">.</span></b></a><span class="header-right"><span class="pulse-dot"></span> PRIVATE AUDIO / REAL-TIME TRANSLATION</span></header>
    <main class="home-layout">
      <section class="hero"><div class="eyebrow"><span class="mini-line"></span> COMMUNICATION, WITHOUT THE LANGUAGE BARRIER</div>
      <h1>Different words.<br><em>Same</em> conversation<span class="period">.</span></h1>
      <p class="lead">Speak naturally in Hindi or English. Hear their original voice. Understand every moment through captions in your language.</p>
      <div class="hero-metrics"><div><b>01</b><span>Private 1:1 calls</span></div><div><b>02</b><span>Offline AI on server</span></div><div><b>03</b><span>Original audio first</span></div></div>
      <div class="sound-illustration"><span>ENGLISH</span><div class="wavelength" aria-hidden="true">${Array.from({length:41},(_,i)=>`<i style="--h:${Math.round(8+Math.abs(Math.sin(i*0.52)*Math.sin(i*.19))*77)}%"></i>`).join('')}</div><span>हिन्दी</span></div>
      </section>
      <section class="form-card"><div class="form-top"><span class="card-number">/ 01 — START HERE</span>${icon('audio-lines',27)}</div>
        <h2>${joining?'Join this conversation':'Create a conversation'}</h2><p class="muted">${joining?'You have been invited to a private voice call.':'A secure room for two people.'} Signed in as ${escapeHtml(currentAccount().name)}. <button type="button" id="sign-out" class="call-btn">Sign out</button></p>
        <form id="start-form"><label for="displayName">YOUR NAME <span>01</span></label><input id="displayName" name="name" autocomplete="nickname" maxlength="48" placeholder="How should we call you?" required value="${escapeHtml(saved?.name||'')}">
          <label for="spokenLanguage">I WILL SPEAK IN <span>02</span></label><div class="radio-grid"><label class="radio-choice"><input type="radio" name="language" value="en" ${saved?.language==='hi'?'':'checked'}><span class="radio-inner"><b>EN</b><span>English</span></span></label><label class="radio-choice"><input type="radio" name="language" value="hi" ${saved?.language==='hi'?'checked':''}><span class="radio-inner"><b>हि</b><span>Hindi</span></span></label></div>
          <p class="helper">Captions will appear in your selected language. Your partner can choose the other language.</p><button type="submit" id="start-button" class="primary-btn">${buttonContent(joining?'Join audio call':'Create private room','arrow-up-right')}</button><div class="form-error" id="form-error" role="alert"></div>
        </form><div class="footnote">${icon('shield-check',16)} Original audio encrypted in transit · No recording by default</div>
      </section>
    <section id="last-call-wrap" class="last-call-actions hidden"><p>Previous session diagnostics are saved on your laptop.</p><button id="download-last-call" class="call-btn">Download previous call CSV</button></section>
    </main><footer class="site-footer"><span>INTERLINE / LIVE INTERPRETER</span><span>EN ↔ HI&nbsp;&nbsp; / &nbsp;&nbsp;VOICE + CAPTIONS</span></footer>
  </div>`;
  mountIcons();
  document.querySelector('#sign-out').onclick=async()=>{try{await signOut();landing();}catch(e){document.querySelector('#form-error').textContent=e.message;}};
  const previous = JSON.parse(sessionStorage.getItem('ps1:last-diagnostics') || 'null');
  if (previous?.roomId && previous?.session) {
    document.querySelector('#last-call-wrap')?.classList.remove('hidden');
    document.querySelector('#download-last-call').onclick=()=>exportDiagnostics(previous.roomId, previous.session);
  }
  document.querySelector('#start-form').onsubmit=async ev=>{
    ev.preventDefault();
    const submit=document.querySelector('#start-button'); const form=ev.target;
    const name=form.elements.name.value.trim(); language=form.elements.language.value;
    if(!name)return;
    submit.disabled=true;submit.textContent='Connecting…';document.querySelector('#form-error').textContent='';
    try{
      let result;
      if(joining){
        result=await post(`/api/rooms/${expectedRoom}/join`,{name,language,...(saved?.session_secret?{session_secret:saved.session_secret}:{invite_secret:inviteSecret})});
      } else {
        submit.textContent='Running security check…';
        const bot_proof=await securityCheck('room');
        submit.textContent='Connecting…';
        result=await post('/api/rooms',{name,language,bot_proof});
      }
      roomId=result.room_id;session=result.session_secret;identity=result.seat.identity;
      language=result.seat.language;inviteUrl=result.invite_url ? `${location.origin}/?room=${roomId}${new URL(result.invite_url).hash}` : (saved?.invite_url||'');
      sessionStorage.setItem('ps1:'+roomId,JSON.stringify({session_secret:session,name,language,invite_url:inviteUrl}));
      history.replaceState({},'',`/?room=${encodeURIComponent(roomId)}`);
      await connect(result);
    }catch(e){document.querySelector('#form-error').textContent=apiError(e);submit.disabled=false;submit.innerHTML=buttonContent(joining?'Join audio call':'Create private room','arrow-up-right');mountIcons();}
  };
}
async function connect(credentials){
  if (window.__PS1_BENCH_MODE__) window.__ps1BenchSeatIdentity = credentials.seat.identity;
  // Never leave an old Room and its event handlers alive after manual retry.
  if (room) { try { await room.disconnect(); } catch {} room=null; }
  connectionEpoch++;
  joinedAt=Date.now();status='connecting';renderCall();
  telemetry.start();
  if(healthTicker)clearInterval(healthTicker);
  healthTicker=setInterval(checkAiHealth, 5000);checkAiHealth();
  if (diagnosticsTicker) clearInterval(diagnosticsTicker);
  let ticks = 0;
  diagnosticsTicker = setInterval(async () => {
    if (++ticks % 6 === 0) telemetry.syncClock().catch(()=>{});
    await Promise.all([telemetry.sampleWebRTC(room),telemetry.sampleApiRTT()]);
    if (roomId) await updateDiagnostics();
  }, 5000);
  updateDiagnostics();
  const instance=new Room({adaptiveStream:true,dynacast:false,stopLocalTrackOnUnpublish:true});
  room=instance;
  instance.on(RoomEvent.TrackSubscribed,(track,pub,participant)=>{
    if(track.kind===Track.Kind.Audio){const el=track.attach();el.dataset.trackSid=pub.trackSid;document.querySelector('#remote-audio')?.append(el);}
    renderPeerStatus();
  });
  instance.on(RoomEvent.TrackUnsubscribed,(track)=>{track.detach().forEach(el=>el.remove());renderPeerStatus();});
  instance.on(RoomEvent.ParticipantConnected,renderPeerStatus);
  instance.on(RoomEvent.ParticipantDisconnected,renderPeerStatus);
  function markReconnecting(){
    status='reconnecting';if (!reconnectStarted) reconnectStarted=performance.now();
    telemetry.add('connection_state',2,{state:'reconnecting'});renderStatus();
  }
  instance.on(RoomEvent.Reconnecting,markReconnecting);
  instance.on(RoomEvent.SignalReconnecting,markReconnecting);
  instance.on(RoomEvent.Reconnected,()=>{
    if (instance !== room) return;
    if(reconnectStarted) telemetry.add('reconnect_outage_ms',performance.now()-reconnectStarted);
    reconnectStarted=0;status='connected';joinedAt=Date.now();captions=[];
    seen.clear();seqBySpeaker.clear();renderCaptions();renderStatus();
    telemetry.syncClock().catch(()=>{});
  });
  instance.on(RoomEvent.Disconnected,()=>{if (instance !== room) return;status='disconnected';telemetry.add('connection_state',0,{state:'disconnected'});renderStatus();});
  instance.on(RoomEvent.DataReceived,(payload, participant, kind, topic)=>onData(payload,participant,topic));
  try{
    await instance.connect(credentials.livekit_url,credentials.livekit_token,{autoSubscribe:true});
    await instance.startAudio();
    await instance.localParticipant.setMicrophoneEnabled(true,{echoCancellation:true,noiseSuppression:true,autoGainControl:true});
    isMuted=false;status='connected';telemetry.add('connection_state',1,{state:'connected'});renderStatus();renderPeerStatus();
  }catch(err){
    status='error';renderStatus();
    document.querySelector('#banner').textContent=`Microphone or connection failed: ${apiError(err)}. Allow mic access and retry.`;
    document.querySelector('#banner').classList.remove('hidden');
    document.querySelector('#retry-btn')?.classList.remove('hidden');
    try{await instance.disconnect();}catch{}
  }
}
function onData(payload,participant,topic){
  // Only API-issued worker identities may supply captions or engine status.
  if(!participant?.identity?.startsWith('agent-') || payload.byteLength>65536)return;
  try{
    const packet=JSON.parse(new TextDecoder().decode(payload));
    if(packet.schema==='ps1.status.v1' && packet.room_id===roomId) {
       const el=document.querySelector('#ai-notice');
       if(el) el.textContent=packet.status==='ready' ? 'Offline translation engine connected. Original voice always takes priority.' : 'Translation temporarily unavailable. Original voice continues.';
       return;
    }
    if(topic && topic!=='ps1.caption.v1')return;
    if(packet.schema!=='ps1.caption.v1'||packet.room_id!==roomId||packet.listener_id!==identity)return;
    if(packet.target_lang!==language)return;
    if(typeof packet.emitted_at_ms!=='number'||packet.emitted_at_ms<joinedAt-1500)return;
    if(telemetry.nowAtServer()-packet.emitted_at_ms>12000){
      telemetry.add('caption_stale',1,{reason:'too_old'},packet.event_id);return;
    }
    if(seen.has(packet.event_id))return;
    const old=seqBySpeaker.get(packet.speaker_id);
    if(old&&old.session_id===packet.session_id&&packet.seq<=old.seq)return;
    seqBySpeaker.set(packet.speaker_id,{session_id:packet.session_id,seq:packet.seq});
    seen.add(packet.event_id);if(seen.size>250)seen.clear();
    if(packet.status==='ok'&&packet.text){
      const existing=captions.findIndex(p=>p.speaker_id===packet.speaker_id && p.segment_id===packet.segment_id);
      if (existing>=0) {
        if(packet.revision>=(captions[existing].revision||0)) captions[existing]=packet;
      } else captions.push(packet);
      captions=captions.slice(-60);
    }
    else if(packet.status==='uncertain_asr'){
      document.querySelector('#ai-notice').textContent='Speech was unclear. Please repeat that sentence. Original audio continues.';
    }
    else if(packet.status!=='ok' && packet.status!=='empty_asr'){document.querySelector('#ai-notice').textContent='Translation temporarily unavailable. Original audio continues.';}
    renderCaptions();
    // The metric ends on browser animation frame, after the caption DOM has been updated.
    requestAnimationFrame(() => {
      if (packet.status !== 'ok' || !packet.text || packet.room_id !== roomId) return;
      if (window.__PS1_BENCH_MODE__) {
        // The first rAF runs before paint; a second rAF provides a conservative
        // post-paint observation for the official fixture metric.
        requestAnimationFrame(() => {
          window.__ps1CaptionPaints ??= [];
          window.__ps1CaptionPaints.push({event_id:packet.event_id, speaker:packet.speaker_id,
            text:packet.text, source_text:packet.source_text, paint_ms:Date.now(), is_final:packet.is_final, seq:packet.seq});
        });
      }
      const paintedAtServer = telemetry.nowAtServer();
      const endpointToPaint = paintedAtServer - packet.captured_at_ms;
      const speechEndEstimate = endpointToPaint + (packet.endpoint_tail_ms || 0);
      const transportMs = paintedAtServer - packet.emitted_at_ms;
      const ctx = {speaker:packet.speaker_id, direction:`${packet.source_lang}->${packet.target_lang}`,
                   clock_error_bound_ms:telemetry.clockErrorBoundMs,segment_id:packet.segment_id};
      if (endpointToPaint >= 0 && packet.is_final) telemetry.add('caption_endpoint_to_paint_ms',endpointToPaint,ctx,packet.event_id);
      if (speechEndEstimate >= 0 && packet.is_final) telemetry.add('caption_speech_end_estimate_ms',speechEndEstimate,ctx,packet.event_id);
      if (transportMs >= 0) telemetry.add('caption_transport_ms',transportMs,ctx,packet.event_id);
      telemetry.add('caption_processing_ms',(packet.asr_ms||0)+(packet.mt_ms||0),ctx,packet.event_id);
    });
  }catch(err){console.warn('Invalid caption packet',err);}
}
function renderCall(){
  const host=Boolean(inviteUrl);
  app.innerHTML=`<div class="app-shell"><header class="call-topbar"><a class="brand" href="/" aria-label="Interline"><span class="brand-mark">I<span>↔</span></span><b>interline<span class="brand-dot">.</span></b></a>
    <div class="call-title"><span>LIVE CONVERSATION</span><b>Voice room / ${escapeHtml(roomId.slice(0,7).toUpperCase())}</b></div><span id="connection-state" class="status-pill"><span class="pulse-dot"></span> ${status==='connected'?'Connected':'Connecting'}</span></header>
    <div id="banner" class="banner hidden" role="status"></div>
    <main class="call-grid"><section class="stage"><div class="section-eyebrow"><span>01 / THE CALL</span><span class="muted">WEBRTC TRANSPORT ENCRYPTED</span></div>
    <div class="room-card"><div class="room-icon">${icon('audio-lines',31)}</div><div class="room-card-label">YOU ARE SPEAKING</div><div class="room-language">${langLabel[language]||'Language'}</div><div class="room-wave">${Array.from({length:43},(_,i)=>`<i style="--h:${Math.round(8+Math.abs(Math.sin(i*.7)*Math.sin(i*.14))*92)}%"></i>`).join('')}</div><div class="me-tag"><span class="presence"></span> MICROPHONE ACTIVE</div></div>
    <div class="participant-row"><div class="person"><span class="avatar">YOU</span><div><b>YOU</b><span>${escapeHtml(language==='en'?'English':'Hindi')} speaker</span></div><span class="participant-online"></span></div>
    <div class="person"><span class="avatar partner">02</span><div><b>PARTNER</b><span id="partner-label">Waiting for someone to join</span></div><span id="partner-state" class="participant-offline"></span></div></div>
    <div class="call-actions"><button id="mute-btn" class="call-btn">${icon('mic',19)} <span>Mute</span></button><button id="invite-btn" class="call-btn ${host?'':'hidden'}">${icon('link-2',19)} <span>Invite</span></button><button id="remove-guest-btn" class="call-btn ${host?'':'hidden'}">Remove guest</button><button id="hangup-btn" class="call-btn end-btn">${icon('square',17)} <span>End call</span></button><button id="retry-btn" class="call-btn hidden">Retry connection</button></div>
    <div class="invite-panel hidden" id="invite-panel"><div class="invite-title">PRIVATE INVITATION LINK <button id="close-invite" aria-label="Close">${icon('x',16)}</button></div><div class="invite-url">${escapeHtml(inviteUrl||'')}</div><button class="copy-btn" id="copy-invite">${icon('copy',15)} Copy secure link</button></div>
    </section><section class="captions"><div class="section-eyebrow"><span>02 / LIVE CAPTIONS</span><span class="live-indicator"><span class="pulse-dot"></span> LIVE</span></div><div class="caption-top"><div><h2>Understand each other.</h2><p>Translated captions from your partner’s speech.</p></div><div class="caption-lang">${icon('headphones',17)} ${langLabel[language]}</div></div>
    <div id="caption-list" class="caption-list"></div><div id="ai-notice" class="caption-footer">${icon('shield-check',16)} Captions processed locally on the server. No external AI API.</div></section></main>
    <section class="diagnostics" id="diagnostics">
      <div class="section-eyebrow"><span>03 / LIVE DIAGNOSTICS</span><span id="diag-save-status" class="muted">Saved on laptop</span></div>
      <div class="diag-header"><div><h2>Latency monitor.</h2><p>Network and translation measurements are saved to SQLite. Export after the call.</p></div>
      <div class="diag-export"><button class="call-btn" id="export-metrics">${icon('arrow-up-right',16)} CSV</button>
      <button class="call-btn" id="export-json">JSON report</button></div></div>
      <div class="diag-grid">
        <div><span>Caption p95 (estimated segment end → paint)</span><b id="diag-caption">—</b></div>
        <div><span>Network RTT (WebRTC / API fallback)</span><b id="diag-rtt">—</b></div>
        <div><span>Incoming jitter</span><b id="diag-jitter">—</b></div>
        <div><span>Packet loss, interval</span><b id="diag-loss">—</b></div>
        <div><span>ASR p95</span><b id="diag-asr">—</b></div>
        <div><span>Translation p95</span><b id="diag-mt">—</b></div>
        <div><span>Worker queue p95</span><b id="diag-queue">—</b></div>
        <div><span>Samples persisted</span><b id="diag-samples">0</b></div>
      </div>
      <div class="diag-analysis"><div><h3>Latency timeline</h3><div id="diag-timeline" class="diag-plot">Collecting samples…</div></div>
      <div><h3>Alerts and directions</h3><div id="diag-alerts" class="diag-alerts">No alerts recorded yet.</div>
      <div id="diag-directions" class="diag-directions"></div></div></div>
      <p class="diag-caveat">Caption delay is estimated from VAD endpoint and clock synchronization; it is not the independently calibrated PS1 phrase-end test. This monitor measures network and processing, not human-perceived audio delay.</p>
    </section>
    <footer class="call-footer"><span>PS1 / LIVE INTERPRETER CALL</span><span>VOICE PATH REMAINS ACTIVE IF TRANSLATION FAILS</span></footer><div id="remote-audio" class="sr-only"></div>
  </div>`;
  mountIcons();renderCaptions();renderPeerStatus();renderStatus();
  document.querySelector('#mute-btn').onclick=async()=>{
    if(!room||status!=='connected')return;
    try{await room.localParticipant.setMicrophoneEnabled(isMuted);isMuted=!isMuted;
       document.querySelector('#mute-btn').innerHTML=isMuted?`${icon('mic-off',19)} <span>Unmute</span>`:`${icon('mic',19)} <span>Mute</span>`;
       document.querySelector('.me-tag').textContent=isMuted?'MICROPHONE MUTED':'MICROPHONE ACTIVE';mountIcons();}catch(e){alert(apiError(e));}
  };
  document.querySelector('#hangup-btn').onclick=leave;
  const removeBtn=document.querySelector('#remove-guest-btn');
  if (removeBtn) removeBtn.onclick=async()=>{
    if(!confirm('End this private room and remove the guest? A new conversation will need a fresh invitation.')) return;
    try{
      await post(`/api/rooms/${roomId}/remove-guest`,{session_secret:session});
      await leave();
    }catch(error){alert(apiError(error));}
  };
  document.querySelector('#invite-btn').onclick=()=>document.querySelector('#invite-panel').classList.toggle('hidden');
  document.querySelector('#close-invite').onclick=()=>document.querySelector('#invite-panel').classList.add('hidden');
  document.querySelector('#copy-invite').onclick=async()=>{try{await navigator.clipboard.writeText(inviteUrl);document.querySelector('#copy-invite').textContent='Copied!';}catch{prompt('Copy the secure invite link:',inviteUrl);}};
  document.querySelector('#retry-btn').onclick=async()=>{
    if (retryActive) return;
    retryActive=true;
    try{const credential=await post(`/api/rooms/${roomId}/refresh`,{session_secret:session});await connect(credential);}
    catch(e){const banner=document.querySelector('#banner');if(banner)banner.textContent=apiError(e);}
    finally{retryActive=false;}
  };
  document.querySelector('#export-metrics').onclick=()=>exportDiagnostics();
  document.querySelector('#export-json').onclick=()=>exportDiagnostics(roomId,session,'json');
}
async function checkAiHealth(){
  try{
    const data=await fetch('/api/health').then(r=>r.json());
    const notice=document.querySelector('#ai-notice');
    if(!notice)return;
    const states={ready:'Offline translation engine connected. Original audio takes priority.',
     offline:'Caption worker offline. Original voice is unaffected.',
     models_unavailable:'Offline models unavailable. Original voice continues.'};
    notice.textContent=states[data.ai_status]||'Caption engine status unknown. Original voice continues.';
  }catch{const notice=document.querySelector('#ai-notice');if(notice)notice.textContent='Caption engine connection unknown. Original voice continues.';}
}
function renderPeerStatus(){
  if(!room)return;
  const others=[...room.remoteParticipants.values()].filter(p=>!p.identity.startsWith('agent-'));
  connectedUsers=others.length;
  const label=document.querySelector('#partner-label');if(label)label.textContent=others.length?'Connected to secure audio':'Waiting for someone to join';
  const dot=document.querySelector('#partner-state');if(dot)dot.className=others.length?'participant-online':'participant-offline';
}
function renderStatus(){
  const badge=document.querySelector('#connection-state');if(badge)badge.innerHTML=`<span class="pulse-dot"></span> ${({connected:'Connected',connecting:'Connecting…',reconnecting:'Reconnecting…',disconnected:'Disconnected',error:'Connection failed'})[status]||status}`;
  const banner=document.querySelector('#banner');if(banner){if(status==='reconnecting'){banner.textContent='Connection interrupted. Retrying without reloading…';banner.classList.remove('hidden');}else if(status==='connected'){banner.classList.add('hidden');document.querySelector('#retry-btn')?.classList.add('hidden');}else if(status==='disconnected'){banner.textContent='Call disconnected. You can reconnect with the same session.';banner.classList.remove('hidden');document.querySelector('#retry-btn')?.classList.remove('hidden');}}
}
function renderCaptions(){
  const panel=document.querySelector('#caption-list');if(!panel)return;
  if(!captions.length){panel.innerHTML=`<div class="empty-captions"><div class="empty-symbol">${icon('audio-lines',42)}</div><h3>Listening for words</h3><p>When your partner begins speaking, their translated words will appear here.</p><div class="caption-loader"><i></i><i></i><i></i><i></i><i></i></div></div>`;mountIcons();return;}
  panel.innerHTML=captions.map(p=>`<article class="caption-entry ${p.is_final?'':'caption-interim'}"><div class="entry-meta"><span class="speaker-indicator"></span><b>${escapeHtml(p.speaker_name)}</b><span>${new Date(p.emitted_at_ms).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})}</span><small>${p.is_final?'FINAL':'INTERIM'}</small></div><p>${escapeHtml(p.text)}</p>${p.source_text?`<details class="caption-source"><summary>Heard in ${p.source_lang==='hi'?'Hindi':'English'}</summary><div>${escapeHtml(p.source_text)}</div></details>`:''}</article>`).join('');panel.scrollTop=panel.scrollHeight;
}
function showMeasure(id, metric, field = 'p95', suffix = ' ms') {
  const el=document.querySelector('#'+id);
  if (!el) return;
  el.textContent = metric?.[field] == null ? '—' :
     `${Number(metric[field]).toFixed(suffix === '%' ? 1 : 0)}${suffix}`;
}
async function updateDiagnostics() {
  if (!session || !roomId || !document.querySelector('#diagnostics')) return;
  try {
    const data=await post(`/api/rooms/${roomId}/metrics/summary`,{session_secret:session});
    const m=data.metrics;
    showMeasure('diag-caption',m.caption_endpoint_to_paint_ms);
    showMeasure('diag-rtt',m.webrtc_rtt_ms || m.api_rtt_ms,'latest');
    showMeasure('diag-jitter',m.webrtc_jitter_ms,'latest');
    showMeasure('diag-loss',m.webrtc_packet_loss_pct,'latest','%');
    showMeasure('diag-asr',m.caption_asr_ms);
    showMeasure('diag-mt',m.caption_mt_ms);
    showMeasure('diag-queue',m.caption_worker_queue_ms);
    document.querySelector('#diag-samples').textContent=String(data.samples);
    document.querySelector('#diag-save-status').textContent='Persisted on laptop · '+telemetry.samples.length+' queued';
    const selected = data.trends.caption_speech_end_estimate_ms || data.trends.caption_endpoint_to_paint_ms || [];
    const svg=document.querySelector('#diag-timeline');
    if (svg) {
      if (selected.length < 2) svg.textContent='Waiting for two translated captions…';
      else {
        const nums=selected.map(p=>p.value), max=Math.max(3000,...nums), W=500, H=115;
        const line=nums.map((v,i)=>`${i*W/(nums.length-1)},${H-v/max*(H-12)}`).join(' ');
        svg.innerHTML=`<svg aria-label="Caption estimated delay trend in milliseconds" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><line x1="0" y1="${H-3000/max*(H-12)}" x2="${W}" y2="${H-3000/max*(H-12)}" stroke="#777" stroke-dasharray="4 5"/><polyline points="${line}" fill="none" stroke="#c4ff5f" stroke-width="2.5" vector-effect="non-scaling-stroke"/></svg><span>${selected.length} recent caption samples · dashed = 3,000 ms (estimated only)</span>`;
      }
    }
    const alerts=document.querySelector('#diag-alerts');
    if(alerts) alerts.innerHTML=(data.alerts.length?data.alerts.map(a=>`<div class="diag-warning">${escapeHtml(a.message)} — ${Number(a.p95??a.count).toFixed(0)}${a.p95!=null?' ms':''}</div>`).join(''):'No threshold alerts in saved samples.');
    const directions=document.querySelector('#diag-directions');
    if(directions) directions.textContent=Object.entries(data.by_direction||{}).map(([dir,metrics])=>`${dir.replace('->',' → ')}: ASR p95 ${Math.round(metrics.caption_asr_ms?.p95||0)}ms, translation p95 ${Math.round(metrics.caption_mt_ms?.p95||0)}ms`).join(' · ');

  } catch { const el=document.querySelector('#diag-save-status');if(el) el.textContent='Save connection unavailable'; }
}
async function exportDiagnostics(targetRoom = roomId, targetSession = session, format = 'csv'){
  if(targetRoom === roomId) await telemetry.flush();
  if (!targetRoom || !targetSession) return;
  try {
    const response=await fetch(`/api/rooms/${targetRoom}/metrics/${format==='json'?'export-json':'export'}`, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({session_secret:targetSession})});
    if(!response.ok) throw new Error('CSV export failed');
    const blob=await response.blob(), url=URL.createObjectURL(blob);
    const a=document.createElement('a');a.href=url;a.download=`ps1-latency-${targetRoom.slice(0,8)}.${format}`;
    document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(err){alert(apiError(err));}
}
async function leave(){
  if(healthTicker)clearInterval(healthTicker);healthTicker=null;
  if(diagnosticsTicker)clearInterval(diagnosticsTicker);diagnosticsTicker=null;
  await telemetry.stop();
  try{await room?.disconnect();}catch{}
  try{if(roomId&&session)await post(`/api/rooms/${roomId}/leave`,{session_secret:session});}catch{}
  if (roomId && session) sessionStorage.setItem('ps1:last-diagnostics',JSON.stringify({roomId,session}));
  sessionStorage.removeItem('ps1:'+roomId);
  history.replaceState({},'', '/');room=null;roomId='';session='';inviteUrl='';identity='';captions=[];landing();
}
getAccount().then(landing).catch(()=>{
  app.innerHTML='<main class="auth-layout"><section class="form-card"><h2>Login service unavailable</h2><p>Please reload in a moment.</p><a href="/">Try again</a></section></main>';
});
