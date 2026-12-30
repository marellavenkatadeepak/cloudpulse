# Social sign-in

Set the following variables on the backend only. Use separate clients for each deployment.
Leave both keys for an unavailable provider empty. Email login stays available.

| Provider | Server settings | Production redirect URI |
| --- | --- | --- |
| Google | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | `https://cloudpulse-inky.vercel.app/api/auth/google/callback` |
| GitHub | `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | `https://cloudpulse-inky.vercel.app/api/auth/github/callback` |

Use `OAUTH_ORIGIN=https://cloudpulse-inky.vercel.app` in production. For development set the origin in the backend environment to the local frontend URL. Register matching callback URLs and route /api through the frontend.

The browser obtains enabled providers from `GET /api/auth/providers`. The backend exchanges a code with PKCE, checks the provider identity and verified email, and sets the existing session and CSRF cookies. Access to an existing account requires its linked provider ID or an explicit connection through **Sign-in methods** while signed in. Never add client secrets to frontend variables or source control.

New social accounts have the analyst role. Existing registration restrictions apply. Provision the initial administrator through the existing email registration workflow before enabling sign-up.

## Passkeys

Sign in with an existing method, open **Sign-in methods** and choose **Add passkey**.
The browser asks for a screen lock or security key. Name the passkey to recognize it later.
Use **Sign in with a passkey** on the same site. Each app has its own credentials.
Adding or removing a passkey requires a sign-in within the last ten minutes.
Removing a passkey revokes it on this account. Remove its local copy in your password manager separately.

The server derives the relying party ID from the hostname of OAUTH_ORIGIN. Set that variable to the exact frontend origin, including the port for local development. Use HTTPS in production or localhost in development.
The server stores credential IDs, public keys, user handles and usage metadata. Each challenge expires in three minutes and is single-use.

## Google through Firebase Spark

Set FIREBASE_WEB_API_KEY on the production API to this project's public Firebase web key.
The matching project ID is pinned in app/firebase_google.py. Enable only Google in Firebase
Authentication and authorize the production frontend hostname. No service account is needed.
The browser uses in-memory Firebase auth only during the popup. The API checks Google's
signature, project, provider and recent authentication before issuing its own session.
To connect an existing account, sign in first and choose Connect Google in Sign-in methods.
