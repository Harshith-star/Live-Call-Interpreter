import { solveChallenge } from 'altcha-lib';
import { deriveKey } from 'altcha-lib/algorithms/web/pbkdf2';
self.onmessage = async ({data}) => {
  try {
    const solution = await solveChallenge({challenge:data.challenge,deriveKey,timeout:45000});
    self.postMessage({id:data.id,solution});
  } catch { self.postMessage({error:'Security check failed. Please retry.'}); }
};
