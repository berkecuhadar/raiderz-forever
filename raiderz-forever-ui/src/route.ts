export interface CharacterName {
  firstName: string;
  lastName: string;
}

export interface CharacterRoute extends CharacterName {
  region: string;
  /** Present on compare links: `#/eu/A/B/vs/C/D`. Both characters share the region. */
  vs?: CharacterName;
}

const REGIONS = new Set(['eu', 'us', 'kr', 'tw']);

const enc = (n: CharacterName) => `${encodeURIComponent(n.firstName)}/${encodeURIComponent(n.lastName)}`;

/** Hash routing works on static hosting such as GitHub Pages. */
export function routeToHash(route: CharacterRoute): string {
  const base = `#/${route.region}/${enc(route)}`;
  return route.vs ? `${base}/vs/${enc(route.vs)}` : base;
}

function readName(first: string, last: string): CharacterName | null {
  const firstName = decodeURIComponent(first).trim();
  const lastName = decodeURIComponent(last).trim();
  return firstName && lastName ? { firstName, lastName } : null;
}

export function parseHash(hash: string): CharacterRoute | null {
  const parts = hash.replace(/^#\/?/, '').split('/');
  if (parts.length !== 3 && !(parts.length === 6 && parts[3] === 'vs')) return null;
  try {
    const region = parts[0].toLowerCase();
    const main = readName(parts[1], parts[2]);
    if (!REGIONS.has(region) || !main) return null;
    if (parts.length === 3) return { region, ...main };
    const vs = readName(parts[4], parts[5]);
    return vs ? { region, ...main, vs } : null;
  } catch {
    return null; // malformed percent-encoding
  }
}

const nameKey = (n: CharacterName) => `${n.firstName.toLowerCase()}/${n.lastName.toLowerCase()}`;

export function routeKey(route: CharacterRoute): string {
  return `${route.region}/${nameKey(route)}${route.vs ? `/vs/${nameKey(route.vs)}` : ''}`;
}

export function sameCharacter(a: CharacterName, b: CharacterName): boolean {
  return nameKey(a) === nameKey(b);
}
