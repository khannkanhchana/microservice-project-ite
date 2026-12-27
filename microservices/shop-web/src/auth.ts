// Login with iam-service: OAuth 2.1 authorization code + PKCE. The website holds no client secret.
const ISSUER = import.meta.env.VITE_IAM_URL ?? 'http://localhost:9000'
const CLIENT = 'shop-web'
const callback = () => `${location.origin}/callback`

const base64url = (bytes: Uint8Array) =>
  btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
const random = () => base64url(crypto.getRandomValues(new Uint8Array(32)))

export async function login(returnTo = location.pathname) {
  const verifier = random()
  const state = random()
  sessionStorage.setItem('login', JSON.stringify({ verifier, state, returnTo }))
  const challenge = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))
  location.assign(`${ISSUER}/oauth2/authorize?` + new URLSearchParams({
    response_type: 'code', client_id: CLIENT, redirect_uri: callback(), scope: 'openid profile email',
    state, code_challenge: base64url(new Uint8Array(challenge)), code_challenge_method: 'S256',
  }))
}

export async function finishLogin(query: string): Promise<string> {
  const params = new URLSearchParams(query)
  const saved = JSON.parse(sessionStorage.getItem('login') ?? 'null')
  sessionStorage.removeItem('login')
  const code = params.get('code')
  if (!saved || !code || params.get('state') !== saved.state) throw new Error('Login failed. Please try again.')
  const response = await fetch('/iam/oauth2/token', {
    method: 'POST',
    body: new URLSearchParams({
      grant_type: 'authorization_code', client_id: CLIENT, code, redirect_uri: callback(),
      code_verifier: saved.verifier,
    }),
  })
  if (!response.ok) throw new Error('Login failed. Please try again.')
  const token = await response.json()
  sessionStorage.setItem('token', JSON.stringify({
    value: token.access_token, idToken: token.id_token, expires: Date.now() + token.expires_in * 1000,
  }))
  return saved.returnTo
}

const session = () => JSON.parse(sessionStorage.getItem('token') ?? 'null')

export function accessToken(): string | null {
  const saved = session()
  return saved && saved.expires > Date.now() ? saved.value : null
}

export function logout() {
  const idToken = session()?.idToken
  sessionStorage.removeItem('token')
  location.assign(idToken
    ? `${ISSUER}/connect/logout?` + new URLSearchParams({
        id_token_hint: idToken, client_id: CLIENT, post_logout_redirect_uri: `${location.origin}/`,
      })
    : '/')
}
