import { createChallenge, verifySolution } from 'altcha-lib';
import { deriveKey } from 'altcha-lib/algorithms/pbkdf2';
import { randomInt, createHash } from 'node:crypto';

// Issued challenges and consumed solutions survive service restarts. A challenge
// is bound to one action; verification always uses our stored parameters.
export class BotProtection {
  constructor(db, secret) {
    this.db = db; this.secret = secret;
    db.exec('CREATE TABLE IF NOT EXISTS bot_challenges (id TEXT PRIMARY KEY, purpose TEXT NOT NULL, challenge TEXT NOT NULL, expires INTEGER NOT NULL)');
    db.exec('CREATE TABLE IF NOT EXISTS bot_limits (key TEXT PRIMARY KEY, count INTEGER NOT NULL, expires INTEGER NOT NULL)');
  }
  limit(address, action, max = 20) {
    const now = Math.floor(Date.now()/1000);
    this.db.prepare('DELETE FROM bot_limits WHERE expires < ?').run(now);
    const key = createHash('sha256').update(this.secret + address + ':' + action + ':' + Math.floor(now/60)).digest('hex');
    const row = this.db.prepare('INSERT INTO bot_limits VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET count=count+1 RETURNING count').get(key, now+120);
    return row.count <= max;
  }
  async issue(purpose) {
    const expires = Math.floor(Date.now()/1000)+120;
    this.db.prepare('DELETE FROM bot_challenges WHERE expires < ?').run(expires-120);
    if (this.db.prepare('SELECT count(*) AS n FROM bot_challenges').get().n >= 2000) throw Error('challenge_capacity');
    const challenge = await createChallenge({algorithm:'PBKDF2/SHA-256', cost:500,
      counter:randomInt(500,1500), deriveKey, expiresAt:expires,
      hmacSignatureSecret:this.secret, data:{purpose}});
    const id = createHash('sha256').update(JSON.stringify(challenge)).digest('hex');
    this.db.prepare('INSERT INTO bot_challenges VALUES (?,?,?,?)').run(id,purpose,JSON.stringify(challenge),expires);
    return {id, challenge};
  }
  async consume(payload, purpose) {
    try {
      if (!payload || typeof payload.id !== 'string' || payload.id.length !== 64) return false;
      // Atomic single-use consumption occurs before the asynchronous proof check.
      const stored = this.db.prepare('DELETE FROM bot_challenges WHERE id=? AND purpose=? AND expires>=? RETURNING challenge').get(payload.id,purpose,Math.floor(Date.now()/1000));
      if (!stored) return false;
      const result = await verifySolution({challenge:JSON.parse(stored.challenge), solution:payload.solution,
        deriveKey, hmacSignatureSecret:this.secret});
      return result.verified === true;
    } catch { return false; }
  }
}
