import test from 'node:test';
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { solveChallenge } from 'altcha-lib';
import { deriveKey } from 'altcha-lib/algorithms/pbkdf2';
import { BotProtection } from '../bot.mjs';

test('proofs are purpose-bound, single use, and survive restart',async()=>{
  const db=new DatabaseSync(':memory:');const secret='test-secret-not-used-by-real-service';
  const bot=new BotProtection(db,secret);const issued=await bot.issue('signup');
  const solution=await solveChallenge({challenge:issued.challenge,deriveKey});
  const payload={id:issued.id,solution};
  assert.equal(await bot.consume(payload,'room'),false);
  assert.equal(await new BotProtection(db,secret).consume(payload,'signup'),true);
  assert.equal(await bot.consume(payload,'signup'),false);
  db.close();
});
test('expiry, malformed solutions, replay races, and rate limits',async()=>{
  const db=new DatabaseSync(':memory:');const bot=new BotProtection(db,'test-secret-only');
  const expired=await bot.issue('room');db.prepare('UPDATE bot_challenges SET expires=0 WHERE id=?').run(expired.id);
  assert.equal(await bot.consume({id:expired.id,solution:{}},'room'),false);
  assert.equal(await bot.consume({id:'wrong'},'room'),false);
  const issued=await bot.issue('signin');const solution=await solveChallenge({challenge:issued.challenge,deriveKey});
  const checks=await Promise.all(Array.from({length:5},()=>bot.consume({id:issued.id,solution},'signin')));
  assert.equal(checks.filter(Boolean).length,1);
  assert.equal(bot.limit('one-client','login',1),true);
  assert.equal(bot.limit('one-client','login',1),false);
  assert.equal(bot.limit('other-client','login',1),true);
  db.close();
});
