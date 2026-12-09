const root = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '');

export const getToken = () => sessionStorage.getItem('arena_token') || '';
export const setToken = (token) => {
  if (token !== getToken()) sessionStorage.removeItem('arena_recent_runs');
  token ? sessionStorage.setItem('arena_token', token) : sessionStorage.removeItem('arena_token');
};

export function mergeRecentRuns(serverRuns, incoming = []) {
  let recent = [];
  try { recent = JSON.parse(sessionStorage.getItem('arena_recent_runs') || '[]'); } catch { /* Start a fresh tab cache. */ }
  const completed = new Map([...recent, ...incoming].filter(run => run?.id && run.evaluation).map(run => [run.id, run]));
  const remembered = [...completed.values()].sort((a,b) => b.started_at.localeCompare(a.started_at)).slice(0, 5);
  try { sessionStorage.setItem('arena_recent_runs', JSON.stringify(remembered)); } catch { /* Storage quota does not invalidate the measured response. */ }
  return [...new Map([...remembered, ...serverRuns, ...incoming].map(run => [run.id,run])).values()]
    .sort((a,b) => b.started_at.localeCompare(a.started_at));
}

export async function api(path, options = {}) {
  const response = await fetch(`${root}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}), ...options.headers },
  });
  const body = await response.json().catch(() => ({ detail: 'The backend returned an unreadable response.' }));
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `Request failed (${response.status}). Check your selections.`);
  return body;
}

export function download(name, content, type = 'application/json') {
  const href = URL.createObjectURL(new Blob([content], { type }));
  const anchor = document.createElement('a'); anchor.href = href; anchor.download = name; anchor.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

export function csv(rows) {
  const cell = (value) => {
    let text = String(value ?? '');
    if (/^[=+@\-\t\r]/.test(text)) text = `'${text}`;
    return `"${text.replaceAll('"', '""')}"`;
  };
  return rows.map(row => row.map(cell).join(',')).join('\r\n');
}
