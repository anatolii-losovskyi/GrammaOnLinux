// Which sites may open inside the Grammarly window.

// Sign-in pages stay in the app so that they share its session.
export const LOGIN_HOSTS = [
  'grammarly.com', 'superhuman.com', 'accounts.google.com', 'appleid.apple.com',
  'facebook.com', 'login.microsoftonline.com', 'login.live.com',
];

export function parse(url) {
  try { return new URL(url); } catch { return null; }
}

export function hostIn(url, hosts) {
  const u = parse(url);
  return !!u && u.protocol === 'https:' &&
    hosts.some((h) => u.hostname === h || u.hostname.endsWith('.' + h));
}

// A link in a document must not open a fake sign-in page here, so other sites
// go to the browser. A company sign-in page that Grammarly redirected to may
// continue on its own site.
export function mayNavigate(from, to) {
  if (hostIn(to, LOGIN_HOSTS)) return true;
  const here = parse(from);
  return here?.protocol === 'https:' && !hostIn(from, LOGIN_HOSTS) && parse(to)?.origin === here.origin;
}
