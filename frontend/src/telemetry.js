/** Lightweight no-audio telemetry client with persistent server-side CSV logs. */
export class Telemetry {
  constructor(getContext) {
    this.getContext = getContext;
    this.samples = [];
    this.clockOffset = 0;        // server epoch ms - local epoch ms
    this.clockErrorBoundMs = null;
    this.prev = new Map();
    this.processing = false;
    this.syncing = false;
    this.timer = null;
  }
  start() {
    if (this.timer) return;
    this.timer = setInterval(() => this.flush(), 4000);
    this.syncClock().catch(() => {});
  }
  stop() {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    return this.flush();
  }
  nowAtServer() { return Date.now() + this.clockOffset; }
  add(metric, value, context = {}, eventId = '') {
    if (typeof value !== 'number' || !Number.isFinite(value)) return;
    const data = {metric, value: Math.round(value * 100) / 100, observed_at_ms:Date.now(), context, event_id:eventId};
    this.samples.push(data);
    if (this.samples.length > 300) this.samples.splice(0, this.samples.length - 300);
  }
  async syncClock() {
    if (this.syncing) return;
    this.syncing = true;
    try {
      const results = [];
      for (let i = 0; i < 5; i++) {
        const t0 = Date.now();
        const r = await fetch('/api/time', {cache:'no-store'});
        const payload = await r.json();
        const t1 = Date.now();
        if (!r.ok) throw new Error('Clock sync unavailable');
        const rtt = t1 - t0;
        results.push({rtt, offset:payload.server_time_ms - ((t0+t1)/2)});
      }
      const sample = results.sort((a,b) => a.rtt - b.rtt)[0];
      this.clockOffset = sample.offset;
      this.clockErrorBoundMs = sample.rtt / 2 + 3; // scheduling/epoch quantization additional uncertainty
      this.add('clock_rtt_ms', sample.rtt);
      this.add('api_rtt_ms',sample.rtt);
      this.add('clock_uncertainty_ms', this.clockErrorBoundMs);
    } finally { this.syncing = false; }
  }
  async flush() {
    const {roomId, session} = this.getContext();
    if (!roomId || !session || this.processing || !this.samples.length) return;
    this.processing = true;
    const batch = this.samples.splice(0, 60);
    try {
      const response = await fetch(`/api/rooms/${encodeURIComponent(roomId)}/metrics`, {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({session_secret:session,samples:batch}), keepalive:true,
      });
      if (!response.ok) throw new Error('telemetry delivery unavailable');
    } catch {
      this.samples.unshift(...batch);
      if (this.samples.length > 300) this.samples.splice(0,this.samples.length-300);
    } finally {this.processing = false;}
  }
  async sampleApiRTT() {
    const t0 = performance.now();
    try {
      const response=await fetch('/api/time', {cache:'no-store'});
      if(response.ok) this.add('api_rtt_ms', performance.now()-t0);
    }catch{}
  }
  async sampleWebRTC(room) {
    if (!room) return;
    for (const peer of room.remoteParticipants.values()) {
      if (peer.identity.startsWith('agent-')) continue;
      for (const pub of peer.audioTrackPublications.values()) {
        const track = pub.track;
        if (!track?.getRTCStatsReport) continue;
        try {
          const report = await track.getRTCStatsReport();
          if (!report) continue;
          for (const row of report.values()) {
            if (row.type === 'inbound-rtp' && (row.kind === 'audio' || row.mediaType === 'audio')) {
              if (typeof row.jitter === 'number') this.add('webrtc_jitter_ms',row.jitter*1000);
              if (typeof row.jitterBufferDelay === 'number' && row.jitterBufferEmittedCount > 0)
                this.add('webrtc_playout_delay_ms',row.jitterBufferDelay/row.jitterBufferEmittedCount * 1000);
              if (typeof row.packetsLost === 'number') {
                const key = `${peer.identity}:${row.id}`;
                const before = this.prev.get(key);
                const lost = Math.max(0,row.packetsLost-(before?.lost ?? row.packetsLost));
                const received = Math.max(0,(row.packetsReceived||0)-(before?.received ?? (row.packetsReceived||0)));
                this.add('webrtc_packets_lost',row.packetsLost,{cumulative:true,peer:peer.identity});
                if (before && lost + received > 0) this.add('webrtc_packet_loss_pct',100*lost/(lost+received));
                this.prev.set(key,{lost:row.packetsLost,received:row.packetsReceived||0});
              }
            }
            if (row.type === 'candidate-pair' && row.state === 'succeeded' && typeof row.currentRoundTripTime === 'number') {
              this.add('webrtc_rtt_ms',row.currentRoundTripTime*1000);
            }
          }
        } catch {} // Browser doesn't expose stats on all devices.
      }
    }
  }
}
