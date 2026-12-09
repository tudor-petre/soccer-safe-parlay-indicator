// Shared site constants and helpers (kept out of App.tsx so React fast refresh works).

export const DISCLAIMER =
  'Research tool, not betting advice. Not affiliated with Polymarket, Kalshi, FotMob or any league. ' +
  'Venue age and location rules apply.'

/** The New York calendar date (YYYY-MM-DD) of an instant: the site's day switcher uses New York dates (SPEC 9). */
export function nyDate(at: Date): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(at)
}

export const initials = (name: string) =>
  name.split(/\s+/).filter(Boolean).map((w) => w[0]).slice(0, 2).join('').toUpperCase()

const NAME: Record<string, string> = { polymarket: 'Polymarket', kalshi: 'Kalshi', fotmob: 'FotMob' }
export const venueName = (v: string) => NAME[v] ?? v
