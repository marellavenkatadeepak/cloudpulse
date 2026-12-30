import { getApps, initializeApp } from '@firebase/app';
import {
  GoogleAuthProvider, browserPopupRedirectResolver, inMemoryPersistence,
  initializeAuth, signInWithPopup, signOut,
} from '@firebase/auth';

export function prepareGoogle(config: {apiKey:string, projectId:string, authDomain:string}) {
  const app = getApps().find(item => item.name === 'google-login') ?? initializeApp(config, 'google-login');
  const auth = initializeAuth(app, { persistence: inMemoryPersistence });
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({prompt: 'select_account'});
  return async () => {
    const result = await signInWithPopup(auth, provider, browserPopupRedirectResolver);
    try {
      return await result.user.getIdToken();
    } finally {
      await signOut(auth);
    }
  };
}
